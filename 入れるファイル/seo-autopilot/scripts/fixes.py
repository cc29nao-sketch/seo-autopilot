"""機械的に安全な修正だけを、ファイルに直接書き込む。

- サイトマップに載っていないページを追加(更新日は git の最終コミット日)
- title / meta description / og:title / og:description の差し替え(AI案を使うとき)

HTML 全体を作り直さず、該当の1行だけを置き換えるので、元の書き方は崩れない。
"""
import html
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import html_files, is_noindex, url_for  # noqa: E402


def git_lastmod(path: Path) -> str:
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cs", "--", str(path)],
                             cwd=path.parent, capture_output=True, text=True, timeout=20).stdout.strip()
        if out:
            return out
    except (OSError, subprocess.SubprocessError):
        pass
    return date.today().isoformat()


def sitemap_excluded(cfg, url):
    """設定 sitemap_exclude に書いたURL(またはその前半)で始まるページは、サイトマップに足さない。"""
    return any(url.startswith(x) for x in cfg.get("sitemap_exclude", []))


def fix_sitemap(cfg):
    """載っていないページを末尾に追加する。既存の行は触らない。追加したURLの一覧を返す。"""
    sm = cfg.get("sitemap_path")
    if not sm:
        return []
    sm_path = cfg["_site_dir"] / sm
    if not sm_path.exists():
        return []
    text = sm_path.read_text(encoding="utf-8")
    listed = {u.strip().rstrip("/") for u in re.findall(r"<loc>(.*?)</loc>", text)}
    added, entries = [], []
    for p in html_files(cfg):
        u = url_for(cfg, p)
        if u.rstrip("/") in listed or p.name == "404.html" or is_noindex(p) or sitemap_excluded(cfg, u):
            continue
        added.append(u)
        entries.append(f"  <url>\n    <loc>{html.escape(u)}</loc>\n    <lastmod>{git_lastmod(p)}</lastmod>\n  </url>\n")
    if entries:
        text = text.replace("</urlset>", "".join(entries) + "</urlset>")
        sm_path.write_text(text, encoding="utf-8")
    return added


def _replace_meta(text, attr, key, new_value):
    pat = re.compile(r'(<meta\s+[^>]*%s=["\']%s["\'][^>]*content=["\'])([^"\']*)(["\'])' % (attr, re.escape(key)), re.I)
    if pat.search(text):
        return pat.sub(lambda m: m.group(1) + html.escape(new_value, quote=True) + m.group(3), text, count=1), True
    # content が先に書かれている場合
    pat2 = re.compile(r'(<meta\s+[^>]*content=["\'])([^"\']*)(["\'][^>]*%s=["\']%s["\'])' % (attr, re.escape(key)), re.I)
    if pat2.search(text):
        return pat2.sub(lambda m: m.group(1) + html.escape(new_value, quote=True) + m.group(3), text, count=1), True
    return text, False


def apply_head_edit(path: Path, new_title=None, new_description=None):
    """title と description を差し替える(og も同じ値に合わせる)。変更した項目名の一覧を返す。"""
    text = path.read_text(encoding="utf-8")
    changed = []
    if new_title:
        t2 = re.sub(r"<title>.*?</title>", lambda m: f"<title>{html.escape(new_title, quote=False)}</title>",
                    text, count=1, flags=re.S)
        if t2 != text:
            text = t2
            changed.append("title")
        text, ok = _replace_meta(text, "property", "og:title", new_title)
        if ok:
            changed.append("og:title")
    if new_description:
        text, ok = _replace_meta(text, "name", "description", new_description)
        if ok:
            changed.append("description")
        text, ok = _replace_meta(text, "property", "og:description", new_description)
        if ok:
            changed.append("og:description")
    if changed:
        path.write_text(text, encoding="utf-8")
    return changed
