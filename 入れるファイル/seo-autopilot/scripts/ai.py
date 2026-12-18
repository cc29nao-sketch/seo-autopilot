"""Claude に、点検結果と検索の数字を渡して改善案を作ってもらう。

- title / description の書き換え案(ファイルに反映する。人がプルリクエストで確認)
- FAQ に足すとよい質問、書くとよい記事のテーマ(提案だけ。ファイルは触らない)
- AI検索(AIO)の定点観測: 決めた質問をウェブ検索つきで聞き、サイトが引用されたか記録する

ANTHROPIC_API_KEY が無いときは何もしない。
"""
import json
import os

from pydantic import BaseModel

SYSTEM = (
    "あなたは日本語サイトのSEO担当です。検索で表示されたのにクリックされていない語句と、"
    "各ページの現在の title・説明文を見て、改善案を出します。"
    "ページに書かれていないこと(実績・数字・料金・地域)を新しく作ってはいけません。"
    "誇大な表現(No.1、必ず、絶対 など)は使いません。title は32文字前後、説明文は80〜110文字を目安にします。"
    "変える理由がはっきりしないページは edits に入れないでください。"
)


class HeadEdit(BaseModel):
    url: str
    new_title: str
    new_description: str
    reason: str


class Suggestions(BaseModel):
    edits: list[HeadEdit]
    faq_ideas: list[str]
    article_ideas: list[str]
    notes: str


ERRORS = []  # このあとレポートに載せる(鍵の誤りなどがあっても点検は止めない)


def explain_error(e):
    name = type(e).__name__
    text = str(e)
    if name == "AuthenticationError":
        return "AIの鍵(ANTHROPIC_API_KEY)が正しくありません。コピーし直して登録し直してください"
    if name == "PermissionDeniedError":
        return "AIの鍵に、このモデルを使う権限がありません"
    if name == "BadRequestError" and ("credit" in text.lower() or "billing" in text.lower()):
        return "AIの利用残高(クレジット)が足りません。Claude Console の「Billing」で購入してください"
    if name == "RateLimitError":
        return "AIの利用回数の上限に一時的に達しました。来週の実行で再度試します"
    if name in ("APIConnectionError", "APITimeoutError", "InternalServerError", "OverloadedError"):
        return "AIのサービスにつながりませんでした(一時的な問題の可能性)。来週の実行で再度試します"
    return f"予期しないエラー({name})"


def _client():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    import anthropic
    return anthropic.Anthropic()


def suggest(cfg, pages, issues, opportunities):
    client = _client()
    if client is None:
        return None
    try:
        return _suggest(client, cfg, pages, issues, opportunities)
    except Exception as e:
        ERRORS.append("AIの改善案を作れませんでした: " + explain_error(e))
        return None


def _suggest(client, cfg, pages, issues, opportunities):
    payload = {"pages": pages, "audit_issues": issues[:60], "search_opportunities": opportunities}
    system = SYSTEM
    if cfg.get("hide_search_data", True):
        system += ("出力は公開される場所に載ります。reason・notes・faq_ideas・article_ideas に、"
                   "検索語句そのもの・表示回数・クリック数・クリック率・順位などの数字を書かないでください。")
    resp = client.messages.parse(
        model=cfg.get("ai_model", "claude-opus-5-5"),
        max_tokens=16000,
        output_config={"effort": "medium"},
        system=system,
        messages=[{"role": "user", "content":
                   "次のデータから、今週の改善案を出してください。edits は最大"
                   f"{cfg.get('max_ai_title_edits', 3)}件まで。\n\n"
                   + json.dumps(payload, ensure_ascii=False)}],
        output_format=Suggestions,
    )
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        ERRORS.append("AIが今回は改善案を出しませんでした(stop_reason: " + str(resp.stop_reason) + ")")
        return None
    out = resp.parsed_output
    out.edits = out.edits[: cfg.get("max_ai_title_edits", 3)]
    return out


def visibility(cfg):
    """AI検索の定点観測。質問ごとに、回答の引用元にサイトのドメインが入っていたかを返す。"""
    client = _client()
    if client is None or not cfg.get("visibility_questions"):
        return None
    domain = cfg.get("visibility_domain", "")
    results = []
    for q in cfg["visibility_questions"]:
        try:
            results.append(_ask(client, cfg, q, domain))
        except Exception as e:
            ERRORS.append(f"AI検索の観測「{q}」ができませんでした: " + explain_error(e))
            if type(e).__name__ in ("AuthenticationError", "PermissionDeniedError", "BadRequestError"):
                break  # 鍵や残高の問題なら、残りの質問も同じ結果になる
    return results or None


def _ask(client, cfg, q, domain):
    resp = client.messages.create(
        model=cfg.get("ai_model", "claude-opus-5-5"),
        max_tokens=4000,
        output_config={"effort": "low"},
        tools=[{"type": "web_search_20260318", "name": "web_search", "max_uses": 3,
                "user_location": {"type": "approximate", "country": "JP"}}],
        messages=[{"role": "user", "content": q + "\n日本語で、候補をいくつか出典付きで答えてください。"}],
    )
    urls = []
    for block in resp.content:
        if block.type == "web_search_tool_result" and isinstance(block.content, list):
            urls += [r.url for r in block.content if getattr(r, "url", None)]
        if block.type == "text":
            for c in (getattr(block, "citations", None) or []):
                if getattr(c, "url", None):
                    urls.append(c.url)
    return {"question": q, "cited": any(domain in u for u in urls),
            "sources": sorted(set(urls))[:8]}
