"""共通: 設定の読み込みと、サイト内のHTMLファイル→公開URLの対応づけ。"""
import json
import os
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parent.parent


def load_config(path=None):
    path = Path(path or os.environ.get("SEO_CONFIG", ROOT / "seo_config.json"))
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    # site_dir は設定ファイルの場所からの相対パス
    cfg["_site_dir"] = (path.parent / cfg.get("site_dir", ".")).resolve()
    return cfg


def html_files(cfg):
    site = cfg["_site_dir"]
    skip = set(cfg.get("exclude_dirs", []))
    for p in sorted(site.rglob("*.html")):
        rel = p.relative_to(site)
        if any(part in skip for part in rel.parts):
            continue
        yield p


def url_for(cfg, path: Path) -> str:
    rel = path.relative_to(cfg["_site_dir"]).as_posix()
    if rel == "index.html":
        rel = ""
    elif rel.endswith("/index.html"):
        rel = rel[: -len("index.html")]
    return urljoin(cfg["base_url"], rel)


def path_for_url(cfg, url: str):
    for p in html_files(cfg):
        if url_for(cfg, p).rstrip("/") == url.rstrip("/"):
            return p
    return None


def is_noindex(path: Path) -> bool:
    """<meta name="robots" content="noindex"> のページは、検索に出さない意図なのでサイトマップに入れない。"""
    import re
    head = path.read_text(encoding="utf-8", errors="ignore")[:20000]
    return bool(re.search(r'<meta[^>]+name=["\']robots["\'][^>]+noindex', head, re.I)
                or re.search(r'<meta[^>]+content=["\'][^"\']*noindex[^>]+name=["\']robots', head, re.I))
