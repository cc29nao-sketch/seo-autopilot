"""失敗しても点検が止まらないことの確認(手元で: python seo-autopilot/tests/test_failures.py)。
本物の鍵は使わない。Google への接続は、偽の鍵で「鍵が無効」と返ってくるところまで実際に行う。"""
import json
import os
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ai  # noqa: E402
import gsc  # noqa: E402

CFG = {"base_url": "https://cnw2026.com/ai/", "gsc_site_url": "sc-domain:cnw2026.com", "gsc_days": 28,
       "ai_model": "claude-opus-5-5", "max_ai_title_edits": 3,
       "visibility_questions": ["q1", "q2"], "visibility_domain": "cnw2026.com"}
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(("OK  " if ok else "NG  ") + name + (f"  → {detail}" if detail else ""))


def fake_key():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                          serialization.NoEncryption()).decode()
    return json.dumps({"type": "service_account", "project_id": "x", "private_key_id": "x", "private_key": pem,
                       "client_email": "nobody@x.iam.gserviceaccount.com", "client_id": "1",
                       "token_uri": "https://oauth2.googleapis.com/token"})


# ---- サーチコンソール ----
def gsc_with(raw):
    if raw is None:
        os.environ.pop("GSC_SERVICE_ACCOUNT_JSON", None)
    else:
        os.environ["GSC_SERVICE_ACCOUNT_JSON"] = raw
    return gsc.fetch(CFG)


r = gsc_with(None); check("GSC 鍵なし → スキップ", "skipped" in r, r.get("skipped"))
r = gsc_with("{こわれたJSON"); check("GSC JSONが壊れている", "形式が正しくありません" in r.get("skipped", ""), r.get("skipped"))
r = gsc_with(json.dumps({"type": "authorized_user"})); check("GSC 別の種類の鍵", "サービスアカウントの鍵ではない" in r.get("skipped", ""), r.get("skipped"))
r = gsc_with(fake_key()); check("GSC 偽の鍵(Googleに実際に問い合わせ)", "鍵が無効" in r.get("skipped", ""), r.get("skipped"))


class Q:
    def __init__(self, v=None, err=None): self.v, self.err = v, err
    def execute(self):
        if self.err: raise self.err
        return self.v


def http_error(status, msg):
    from googleapiclient.errors import HttpError
    resp = type("R", (), {"status": status, "reason": "x"})()
    return HttpError(resp, json.dumps({"error": {"message": msg}}).encode())


def svc(owned=None, list_err=None, query_err=None):
    rows = {"rows": [{"keys": ["https://cnw2026.com/ai/", "語句"], "clicks": 1, "impressions": 50, "ctr": 0.02, "position": 9.0}]}
    class SA:
        def query(self, siteUrl, body):
            svc.used = siteUrl
            return Q(rows, query_err)
    class S:
        def sites(self): return type("L", (), {"list": lambda s: Q({"siteEntry": [{"siteUrl": u} for u in (owned or [])]}, list_err)})()
        def searchanalytics(self): return SA()
    return S()


def gsc_mock(service):
    os.environ["GSC_SERVICE_ACCOUNT_JSON"] = json.dumps({"x": 1})
    with mock.patch("google.oauth2.service_account.Credentials.from_service_account_info", return_value=None), \
         mock.patch("googleapiclient.discovery.build", return_value=service):
        return gsc.fetch(CFG)


r = gsc_mock(svc(owned=["https://cnw2026.com/"])); check("GSC URL形式で登録 → 自動で選ぶ", r.get("site") == "https://cnw2026.com/", r.get("site"))
r = gsc_mock(svc(owned=["sc-domain:cnw2026.com", "https://cnw2026.com/"])); check("GSC 両方ある → 設定の形式を優先", r.get("site") == "sc-domain:cnw2026.com", r.get("site"))
r = gsc_mock(svc(owned=["https://cnw2026.com/ai/"])); check("GSC フォルダ単位(/ai/)で登録 → 自動で選ぶ", r.get("site") == "https://cnw2026.com/ai/", r.get("site"))
r = gsc_mock(svc(owned=[])); check("GSC 権限をまだ付けていない", "どのプロパティにも" in r.get("skipped", ""), r.get("skipped"))
r = gsc_mock(svc(owned=["https://other.example/"])); check("GSC 別サイトだけ見える", "このサイトのものが" in r.get("skipped", "") and "other" not in r.get("skipped", ""), r.get("skipped"))
r = gsc_mock(svc(list_err=http_error(403, "Search Console API has not been used in project 1 before or it is disabled. SERVICE_DISABLED")))
check("GSC APIが有効になっていない", "有効になっていません" in r.get("skipped", ""), r.get("skipped"))
r = gsc_mock(svc(owned=["https://cnw2026.com/"], query_err=http_error(403, "User does not have sufficient permission")))
check("GSC 権限不足", "権限がありません" in r.get("skipped", ""), r.get("skipped"))

# ---- AIの提案を公開リポジトリに載せない ----
import run_weekly  # noqa: E402
from types import SimpleNamespace  # noqa: E402
_s = SimpleNamespace(faq_ideas=["秘密のFAQ案"], article_ideas=["秘密の記事テーマ"], notes="秘密のメモ")
_t = "\n".join(run_weekly.ai_section({}, _s))
check("AI提案 初期値は中身を載せない", "秘密" not in _t and "FAQ案 1件" in _t, _t.splitlines()[-2] if _t else "")
_t = "\n".join(run_weekly.ai_section({"hide_ai_suggestions": False}, _s))
check("AI提案 false にすると中身を載せる", "秘密のFAQ案" in _t and "秘密のメモ" in _t, "表示あり")

# ---- AI(本物のSDKに、偽の応答を返す) ----
import anthropic  # noqa: E402
import anthropic._base_client as _bc  # noqa: E402
httpx = getattr(_bc, "httpx2", None) or getattr(_bc, "httpx")  # SDKが使っている版に合わせる


def ai_client(status, body):
    def handler(req):
        return httpx.Response(status, json=body, headers={"request-id": "x"})
    return anthropic.Anthropic(api_key="test", max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def run_ai(status, body):
    ai.ERRORS.clear()
    os.environ["ANTHROPIC_API_KEY"] = "test"
    with mock.patch("anthropic.Anthropic", return_value=ai_client(status, body)):
        s = ai.suggest(CFG, [], [], [])
        v = ai.visibility(CFG)
    return s, v, list(ai.ERRORS)


err = lambda t, m: {"type": "error", "error": {"type": t, "message": m}}
s, v, e = run_ai(401, err("authentication_error", "invalid x-api-key"))
check("AI 鍵が違う", s is None and v is None and "正しくありません" in e[0] and len(e) == 2, " / ".join(e))
s, v, e = run_ai(400, err("invalid_request_error", "Your credit balance is too low"))
check("AI 残高不足", "クレジット" in e[0], e[0])
s, v, e = run_ai(429, err("rate_limit_error", "rate"))
check("AI 回数上限", "上限" in e[0], e[0])
s, v, e = run_ai(529, err("overloaded_error", "overloaded"))
check("AI 混雑", "つながりませんでした" in e[0] or "予期しない" in e[0], e[0])
ok_body = {"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "stop_reason": "end_turn",
           "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
           "content": [{"type": "text", "text": json.dumps({"edits": [{"url": "https://cnw2026.com/ai/", "new_title": "t",
                       "new_description": "d", "reason": "r"}] * 5, "faq_ideas": ["f"], "article_ideas": ["a"], "notes": ""})}]}
s, v, e = run_ai(200, ok_body)
check("AI 正常(改善案は最大3件に絞る)", s is not None and len(s.edits) == 3 and not e, f"{len(s.edits) if s else None}件")

print(f"\n{sum(results)}/{len(results)} 件OK")
sys.exit(0 if all(results) else 1)
