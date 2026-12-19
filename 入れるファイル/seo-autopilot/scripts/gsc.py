"""Google サーチコンソールから、直近の検索の数字を取ってくる(読むだけ)。

必要なもの: サービスアカウントの鍵(JSON)を GitHub の Secrets「GSC_SERVICE_ACCOUNT_JSON」に入れ、
そのサービスアカウントのメールアドレスを、サーチコンソールに「制限付き」ユーザーとして追加しておく。
鍵が無いときは何もせず空を返す(ほかの処理は止めない)。
"""
import json
import os
from datetime import date, timedelta
from urllib.parse import urlparse


def fetch(cfg):
    """失敗しても例外は出さず {"skipped": 理由} を返す(点検は止めない)。"""
    raw = os.environ.get("GSC_SERVICE_ACCOUNT_JSON")
    if not raw:
        return {"skipped": "GSC_SERVICE_ACCOUNT_JSON が未設定のため、サーチコンソールの数字は取っていません"}
    try:
        return _fetch(cfg, raw)
    except Exception as e:  # 鍵の誤り・権限不足・通信エラーなど。点検は止めない
        return {"skipped": "サーチコンソールの数字を取れませんでした: " + explain_error(e)
                           + "(点検とサイトマップの修正は通常どおり行っています)"}


def explain_error(e):
    """よくある失敗を、直し方がわかる日本語にする。"""
    name = type(e).__name__
    text = str(e)
    status = getattr(getattr(e, "resp", None), "status", None)
    if isinstance(e, json.JSONDecodeError):
        return ("鍵(GSC_SERVICE_ACCOUNT_JSON)の形式が正しくありません。ダウンロードしたJSONファイルの中身を、"
                "最初の { から最後の } まで全部そのまま貼り付けてください")
    if isinstance(e, (ValueError, KeyError)) and ("private_key" in text or "client_email" in text
                                                   or "service_account" in text or "token_uri" in text):
        return "鍵(GSC_SERVICE_ACCOUNT_JSON)がサービスアカウントの鍵ではないようです。サービスアカウントの「鍵を追加→JSON」で作ったファイルを使ってください"
    if isinstance(e, ModuleNotFoundError):
        return "必要な部品が入っていません(requirements.txt を確認してください)"
    if status == 403 and ("has not been used" in text or "SERVICE_DISABLED" in text or "is disabled" in text):
        return "Google Cloud で「Google Search Console API」が有効になっていません。有効にしてから数分待ってください"
    if status in (401, 403):
        return ("サービスアカウントに、このサイトのサーチコンソールを見る権限がありません。サーチコンソールの"
                "「設定→ユーザーと権限」に、サービスアカウントのメールアドレスを追加してください")
    if status == 400 and "invalid_grant" in text:
        return "鍵が無効になっています(削除された鍵の可能性)。新しい鍵を作り直してください"
    if "invalid_grant" in text or "RefreshError" in name:
        return "鍵が無効です(削除された鍵か、作成直後で反映待ちの可能性)。数分待つか、鍵を作り直してください"
    return f"予期しないエラー({name})"


def candidate_sites(cfg):
    """設定の gsc_site_url を先に、次にドメイン形式・URL形式(https / www あり)を試す。"""
    host = urlparse(cfg["base_url"]).netloc
    bare = host[4:] if host.startswith("www.") else host
    base = cfg["base_url"] if cfg["base_url"].endswith("/") else cfg["base_url"] + "/"
    # 最後の base は「https://example.com/ai/」のように、フォルダ単位で登録したプロパティ用
    cands = [cfg.get("gsc_site_url"), f"sc-domain:{bare}", f"https://{host}/", f"https://www.{bare}/",
             f"http://{host}/", base]
    out = []
    for c in cands:
        if c and c not in out:
            out.append(c)
    return out


def _fetch(cfg, raw):
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    creds = service_account.Credentials.from_service_account_info(
        json.loads(raw), scopes=["https://www.googleapis.com/auth/webmasters.readonly"])
    svc = build("searchconsole", "v1", credentials=creds, cache_discovery=False)
    end = date.today() - timedelta(days=3)  # 数字が確定するまで2〜3日かかる
    start = end - timedelta(days=cfg.get("gsc_days", 28))
    prefix = cfg["base_url"]

    # このサービスアカウントが見られるプロパティの中から、合うものを選ぶ
    owned = {e["siteUrl"] for e in svc.sites().list().execute().get("siteEntry", [])}
    cands = candidate_sites(cfg)
    site = next((c for c in cands if c in owned), None)
    if site is None:
        if not owned:
            return {"skipped": "サーチコンソールの数字を取れませんでした: このサービスアカウントは、まだどのプロパティにも"
                               "追加されていません。サーチコンソールの「設定→ユーザーと権限」で、サービスアカウントの"
                               "メールアドレスを「制限付き」で追加してください(反映まで数分かかることがあります。追加画面で「メールアドレスが見つかりませんでした」と出た場合は、作ったばかりのサービスアカウントで起きるGoogle側の不具合なので、数時間〜1日以上おいてもう一度追加してください)"}
        return {"skipped": "サーチコンソールの数字を取れませんでした: 見られるプロパティの中に、このサイトのものが"
                           "ありません。サーチコンソールで、このサイトのプロパティにサービスアカウントを追加したか確認してください"}

    def query(dims, limit=250):
        body = {"startDate": start.isoformat(), "endDate": end.isoformat(), "dimensions": dims,
                "rowLimit": limit,
                "dimensionFilterGroups": [{"filters": [{"dimension": "page", "operator": "contains",
                                                        "expression": prefix}]}]}
        return svc.searchanalytics().query(siteUrl=site, body=body).execute().get("rows", [])

    pages = [{"page": r["keys"][0], "clicks": r["clicks"], "impressions": r["impressions"],
              "ctr": round(r["ctr"], 4), "position": round(r["position"], 1)} for r in query(["page"])]
    pairs = [{"page": r["keys"][0], "query": r["keys"][1], "clicks": r["clicks"], "impressions": r["impressions"],
              "ctr": round(r["ctr"], 4), "position": round(r["position"], 1)} for r in query(["page", "query"], 500)]
    return {"period": f"{start}〜{end}", "site": site, "pages": pages, "queries": pairs}


def opportunities(data, min_impr=20):
    """表示はされているのにクリックが少ない組み合わせ(=title・説明文を直す価値がある)を選ぶ。"""
    if not data or "queries" not in data:
        return []
    rows = [q for q in data["queries"] if q["impressions"] >= min_impr and q["ctr"] < 0.03]
    rows += [q for q in data["queries"] if 8 <= q["position"] <= 20 and q["impressions"] >= min_impr // 2]
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: -r["impressions"]):
        k = (r["page"], r["query"])
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out[:30]
