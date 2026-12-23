"""毎週の本体。GitHub Actions から呼ばれる(手元でも動く)。

1. 点検(audit) → 2. 安全な修正(サイトマップ) → 3. サーチコンソールの数字
→ 4. AIの改善案(title・説明文はファイルに反映、FAQ・記事案は提案だけ) → 5. AI検索の定点観測
→ 6. レポート(seo-autopilot/reports/日付.md)と、プルリクエストの本文(pr_body.md)を書き出す

ファイルを変えるだけで、公開はしない。公開は人がプルリクエストを確認して反映したときだけ。
"""
import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai  # noqa: E402
import audit  # noqa: E402
import fixes  # noqa: E402
import gsc  # noqa: E402
from common import ROOT, load_config, path_for_url  # noqa: E402

LEVEL_JA = {"error": "要修正", "warn": "直したほうがよい", "info": "参考"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--no-ai", action="store_true", help="AIを使わない(点検とサイトマップだけ)")
    args = ap.parse_args()
    cfg = load_config(args.config)

    before = audit.run(cfg)
    sitemap_added = fixes.fix_sitemap(cfg)

    gsc_data = gsc.fetch(cfg)
    opps = gsc.opportunities(gsc_data)

    sugg, vis, head_changes = None, None, []
    if not args.no_ai:
        sugg = ai.suggest(cfg, before["pages"], before["issues"], opps)
        if sugg:
            for e in sugg.edits:
                p = path_for_url(cfg, e.url)
                if p:
                    old = next((pg for pg in before["pages"] if pg["url"].rstrip("/") == e.url.rstrip("/")), {})
                    changed = fixes.apply_head_edit(p, e.new_title, e.new_description)
                    if changed:
                        head_changes.append({"url": e.url, "old_title": old.get("title"), "new_title": e.new_title,
                                             "old_description": old.get("description"),
                                             "new_description": e.new_description, "reason": e.reason})
        vis = ai.visibility(cfg)

    after = audit.run(cfg)
    if cfg.get("hide_search_data", True) or cfg.get("hide_ai_suggestions", True):
        for c in head_changes:  # 公開リポジトリでは理由(検索語句・数字が入りうる)を残さない
            c["reason"] = "検索結果での表示に対してクリックが少ないため(詳しい数字はサーチコンソールで)"

    hide = cfg.get("hide_search_data", True)
    lines = [f"# SEO・AI検索 自動点検レポート {date.today().isoformat()}", "",
             f"対象: {cfg['base_url']}", ""]
    lines += ["## 今週の変更(このプルリクエストに入っているもの)", ""]
    if not sitemap_added and not head_changes:
        lines.append("- 今週はファイルの変更はありません")
    for u in sitemap_added:
        lines.append(f"- サイトマップに追加: {u}")
    for c in head_changes:
        lines += [f"- **{c['url']}**",
                  f"  - title: 「{c['old_title']}」→「{c['new_title']}」",
                  f"  - 説明文: 「{c['old_description']}」→「{c['new_description']}」",
                  f"  - 理由: {c['reason']}"]
    lines += ["", f"## 点検結果(直す前 {len(before['issues'])} 件 → 直した後 {len(after['issues'])} 件)", ""]
    order = {"error": 0, "warn": 1, "info": 2}
    issues = sorted(after["issues"], key=lambda i: (order[i["level"]], i["file"]))
    counts = {lv: sum(1 for i in issues if i["level"] == lv) for lv in order}
    lines.append("、".join(f"{LEVEL_JA[lv]} {n}件" for lv, n in counts.items()))
    lines.append("")
    for i in issues:
        if i["level"] != "info":
            lines.append(f"- [{LEVEL_JA[i['level']]}] {i['file']}: {i['message']}")
    infos = [i for i in issues if i["level"] == "info"]
    if infos:
        lines += ["", "<details><summary>参考(" + str(len(infos)) + "件)</summary>", ""]
        lines += [f"- {i['file']}: {i['message']}" for i in infos]
        lines += ["", "</details>"]
    lines += ["", "## サーチコンソール", ""]
    if "skipped" in gsc_data:
        lines.append(f"- {gsc_data['skipped']}")
    elif hide:
        lines.append(f"- 期間 {gsc_data['period']} の数字を読み、AIの改善案にだけ使いました。")
        lines.append("- このリポジトリは公開のため、検索語句や数字はここ(プルリクエスト・実行記録)には載せていません。"
                     "数字はサーチコンソールの画面でご確認ください。")
    else:
        lines.append(f"- 期間: {gsc_data['period']}")
        for pg in sorted(gsc_data["pages"], key=lambda r: -r["impressions"])[:10]:
            lines.append(f"- {pg['page']}: 表示 {pg['impressions']} / クリック {pg['clicks']} / 平均順位 {pg['position']}")
        if opps:
            lines += ["", "表示はあるのにクリックが少ない語句:"]
            lines += [f"- 「{o['query']}」 表示 {o['impressions']} / クリック率 {o['ctr']:.1%} / 順位 {o['position']}"
                      for o in opps[:10]]
    lines += ai_section(cfg, sugg)
    if ai.ERRORS:
        lines += ["", "## うまくいかなかったこと(点検とサイトマップの修正は行っています)", ""]
        lines += [f"- {m}" for m in ai.ERRORS]
    if vis:
        lines += ["", "## AI検索に出ているか(定点観測)", "",
                  "※AIの答えは毎回変わるので、1回の結果より数週間の流れで見てください", ""]
        for v in vis:
            lines.append(f"- {'○ 引用あり' if v['cited'] else '× 引用なし'}: {v['question']}")
    lines += ["", "---", "※順位やAI検索での表示を保証するものではありません。"]
    report = "\n".join(lines) + "\n"

    rep_dir = ROOT / "reports"
    rep_dir.mkdir(exist_ok=True)
    (rep_dir / f"{date.today().isoformat()}.md").write_text(report, encoding="utf-8")
    (ROOT / "pr_body.md").write_text(report, encoding="utf-8")
    (rep_dir / "latest.json").write_text(json.dumps(
        {"before": before, "after": after, "sitemap_added": sitemap_added, "head_changes": head_changes,
         "visibility": vis}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(report)

    # プルリクエストに入れるファイルの指定を、GitHub Actions に渡す
    paths = ["*.html", "seo-autopilot/reports/*"]
    sm = cfg.get("sitemap_path")
    if sm and (cfg["_site_dir"] / sm).exists():
        paths.insert(1, (cfg["_site_dir"] / sm).resolve().relative_to(ROOT.parent.resolve()).as_posix())
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write("add_paths<<EOF\n" + "\n".join(paths) + "\nEOF\n")


def ai_section(cfg, sugg):
    """AIの提案(FAQ案・記事テーマ・メモ)の欄。hide_ai_suggestions が true(初期値)なら件数だけ書く。"""
    if not sugg:
        return []
    lines = ["", "## AIからの提案(ファイルは変えていません。採用するかは人が決めます)", ""]
    if cfg.get("hide_ai_suggestions", True):
        lines.append(f"- FAQ案 {len(sugg.faq_ideas)}件・記事テーマ {len(sugg.article_ideas)}件"
                     + ("・メモ1件" if sugg.notes else "") + "がありますが、このリポジトリは公開のため、"
                     "提案の中身はここ(プルリクエスト・レポート・実行記録)には載せていません。")
        lines.append("- 中身を見るときは、リポジトリを非公開にしてから、設定の hide_ai_suggestions を false にしてください。")
        return lines
    lines += ["FAQに足すとよい質問:"] + [f"- {q}" for q in sugg.faq_ideas]
    lines += ["", "書くとよい記事のテーマ:"] + [f"- {a}" for a in sugg.article_ideas]
    if sugg.notes:
        lines += ["", sugg.notes]
    return lines


if __name__ == "__main__":
    main()
