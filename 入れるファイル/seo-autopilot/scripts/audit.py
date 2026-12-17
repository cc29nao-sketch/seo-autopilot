"""サイトのHTMLを点検して、問題の一覧(JSON)を返す。ファイルは書き換えない。

チェック項目:
  title の有無・長さ / meta description の有無・長さ / h1 が1つか /
  画像の alt / canonical / 構造化データ(JSON-LD)が壊れていないか・種類 /
  FAQ が画面にあるのに FAQPage が無い / Service に料金(offers)が無い /
  サイト内リンク切れ / サイトマップに載っていないページ
"""
import json
import re
import sys
from pathlib import Path
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import html_files, is_noindex, load_config, url_for  # noqa: E402


def ld_types(obj, out):
    if isinstance(obj, list):
        for o in obj:
            ld_types(o, out)
    elif isinstance(obj, dict):
        t = obj.get("@type")
        if t:
            out.extend(t if isinstance(t, list) else [t])
        for v in obj.values():
            ld_types(v, out)
    return out


def find_services_without_offers(obj, out):
    if isinstance(obj, list):
        for o in obj:
            find_services_without_offers(o, out)
    elif isinstance(obj, dict):
        if obj.get("@type") == "Service" and "offers" not in obj and "hasOfferCatalog" not in obj:
            out.append(obj.get("name", "(名前なし)"))
        for v in obj.values():
            find_services_without_offers(v, out)
    return out


def audit_page(cfg, path: Path, known_urls: set):
    issues = []
    html = path.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    url = url_for(cfg, path)

    def add(level, code, msg):
        issues.append({"url": url, "file": str(path.relative_to(cfg["_site_dir"])),
                       "level": level, "code": code, "message": msg})

    lang = (soup.html.get("lang", "") if soup.html else "").lower()
    is_ja = lang.startswith("ja") or not lang
    title = soup.title.get_text(strip=True) if soup.title else ""
    if not title:
        add("error", "title_missing", "title がありません")
    elif is_ja and len(title) > cfg.get("title_max", 50):
        add("warn", "title_long", f"title が {len(title)} 文字で、検索結果で途中が切れる可能性があります")

    desc_tag = soup.find("meta", attrs={"name": "description"})
    desc = (desc_tag.get("content") or "").strip() if desc_tag else ""
    if not desc:
        add("error", "desc_missing", "meta description がありません")
    elif not is_ja:
        pass
    elif len(desc) < cfg.get("description_min", 70):
        add("info", "desc_short", f"meta description が {len(desc)} 文字と短めです")
    elif len(desc) > cfg.get("description_max", 120):
        add("info", "desc_long", f"meta description が {len(desc)} 文字で、途中が切れる可能性があります")

    h1s = soup.find_all("h1")
    if len(h1s) != 1:
        add("warn", "h1_count", f"h1 が {len(h1s)} 個あります(1個が基本)")

    no_alt = [img.get("src", "") for img in soup.find_all("img") if not (img.get("alt") or "").strip()]
    if no_alt:
        add("warn", "img_alt", f"alt の無い画像が {len(no_alt)} 枚: {', '.join(no_alt[:3])}")

    canon = soup.find("link", rel="canonical")
    if not canon:
        add("warn", "canonical_missing", "canonical がありません")
    elif canon.get("href", "").rstrip("/") != url.rstrip("/"):
        add("info", "canonical_diff", f"canonical が {canon.get('href')} を指しています")

    types = []
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(s.string or "")
        except json.JSONDecodeError as e:
            add("error", "jsonld_broken", f"構造化データの書き方が壊れています: {e}")
            continue
        ld_types(data, types)
        for name in find_services_without_offers(data, []):
            add("info", "service_no_offers",
                f"構造化データの Service「{name}」に料金(offers)がありません。ページに料金表があるなら追加できます")
    if not types:
        add("info", "jsonld_missing", "構造化データ(JSON-LD)がありません")

    visible_faq = soup.find_all("details") or soup.find(string=re.compile("よくある(ご)?質問"))
    if visible_faq and "FAQPage" not in types:
        add("info", "faq_no_schema", "画面に FAQ があるのに、構造化データの FAQPage がありません")

    # サイト内リンク切れ(同じリポジトリ内のページだけ確認)
    base = urlparse(cfg["base_url"])
    for a in soup.find_all("a", href=True):
        target = urljoin(url, a["href"]).split("#")[0].split("?")[0]
        t = urlparse(target)
        if t.netloc != base.netloc or not t.path.startswith(base.path):
            continue
        last = t.path.rsplit("/", 1)[-1]
        if "." in last and not last.endswith(".html"):
            continue  # ファイルのダウンロード(画像・PDF・Excel等)はページではないので対象外
        if any(t.path.startswith(px) for px in cfg.get("skip_link_prefixes", [])):
            continue  # 別のリポジトリで管理しているページ
        if target.rstrip("/") not in known_urls:
            add("warn", "broken_link", f"リンク先が見つかりません: {a['href']}")

    seen, uniq = set(), []
    for i in issues:
        k = (i["file"], i["message"])
        if k not in seen:
            seen.add(k)
            uniq.append(i)
    return uniq, {"url": url, "title": title, "description": desc, "jsonld_types": sorted(set(types))}


def sitemap_issues(cfg, known_urls):
    sm = cfg.get("sitemap_path")
    if not sm:
        return []
    sm_path = cfg["_site_dir"] / sm
    if not sm_path.exists():
        return [{"url": "", "file": sm, "level": "warn", "code": "sitemap_missing", "message": "sitemap.xml がありません"}]
    listed = {u.strip().rstrip("/") for u in re.findall(r"<loc>(.*?)</loc>", sm_path.read_text(encoding="utf-8"))}
    indexable = {url_for(cfg, p).rstrip('/') for p in html_files(cfg) if not is_noindex(p) and p.name != '404.html'
                 and not any(url_for(cfg, p).startswith(x) for x in cfg.get('sitemap_exclude', []))}
    missing = sorted(u for u in indexable if u not in listed)
    if missing:
        return [{"url": "", "file": sm, "level": "warn", "code": "sitemap_incomplete",
                 "message": f"サイトマップに載っていないページが {len(missing)} 件: " + ", ".join(missing[:5])
                 + (" ほか" if len(missing) > 5 else ""), "missing": missing}]
    return []


def run(cfg):
    files = list(html_files(cfg))
    known = {url_for(cfg, p).rstrip("/") for p in files}
    issues, pages = [], []
    for p in files:
        i, info = audit_page(cfg, p, known)
        issues += i
        pages.append(info)
    issues += sitemap_issues(cfg, known)
    return {"pages": pages, "issues": issues}


if __name__ == "__main__":
    result = run(load_config(sys.argv[1] if len(sys.argv) > 1 else None))
    print(json.dumps(result, ensure_ascii=False, indent=2))
