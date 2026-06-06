import re
from urllib.parse import urlparse, parse_qs
from services import embeddings, vectorstore, bm25_index
from config import EMBED_BATCH_SIZE, MODEL_VERSION

# Search query params per domain
_SEARCH_PARAMS = {
    "google.com":     "q",
    "bing.com":       "q",
    "duckduckgo.com": "q",
    "yahoo.com":      "p",
    "youtube.com":    "search_query",
    "amazon.com":     "k",
    "reddit.com":     "q",
}

# Generic/useless titles to skip
_SKIP_TITLES = {
    "sign in", "log in", "login", "signin", "create account", "register",
    "404", "page not found", "403", "access denied", "error",
    "google", "youtube", "amazon", "bing", "home", "new tab",
    "untitled", "",
}

# Redirect/shortener domains to skip
_SKIP_DOMAINS = {"bit.ly", "t.co", "tinyurl.com", "goo.gl", "ow.ly", "buff.ly"}

# Strips trailing "- Site Name" or "— Site Name" suffix from titles
_SITE_SUFFIX = re.compile(r"\s*[-|—–]\s*[^-|—–]{2,40}$")

# Strips emojis and special symbols using Unicode categories
import unicodedata

def _strip_emoji(text: str) -> str:
    return "".join(
        c for c in text
        if not (
            unicodedata.category(c) in ("So", "Sm", "Sk")  # symbols
            or ord(c) > 0x2500  # misc symbols, dingbats, emoji blocks
        )
    )

# Strips hashtags like #trending #shorts
_HASHTAGS = re.compile(r"\s*#\w+")


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.replace("www.", "")
    except Exception:
        return ""


def _build_doc(url: str, title: str) -> str | None:
    """
    Returns a clean document string for embedding, or None if the page should be skipped.
    """
    try:
        p = urlparse(url)
    except Exception:
        return None

    domain = p.netloc.replace("www.", "")
    path = p.path

    # Skip browser internals and extension pages
    if url.startswith(("chrome://", "chrome-extension://", "about:", "moz-extension://")):
        return None

    # Skip redirect services
    if domain in _SKIP_DOMAINS:
        return None

    # Skip redirect paths
    if "redirect" in path and domain in _SEARCH_PARAMS:
        return None

    # Search pages — extract the query from URL params.
    # Must run BEFORE the title filter: search result pages have generic titles
    # like "YouTube" or "Google" that would otherwise be incorrectly skipped.
    if domain in _SEARCH_PARAMS:
        params = parse_qs(p.query)
        q = params.get(_SEARCH_PARAMS[domain], [None])[0]
        if q:
            q_lower = q.strip().lower()
            site_name = domain.split(".")[0].lower()
            # Skip trivial searches: searching for the site itself or another known platform
            _PLATFORMS = {
                "youtube", "google", "bing", "github", "reddit", "twitter",
                "instagram", "amazon", "netflix", "facebook", "tiktok", "linkedin",
            }
            if q_lower in _PLATFORMS or q_lower in (site_name, domain):
                return None
            site = domain.split(".")[0].capitalize()
            return f"Searched {site} for: {q}"

    # Skip generic/useless titles (checked after search extraction so that
    # pages like youtube.com/watch with title "YouTube" still fall through
    # to the meaningful-page path if they have no search_query param)
    if title.lower().strip() in _SKIP_TITLES:
        return None

    # Meaningful page — clean title
    cleaned = _SITE_SUFFIX.sub("", title).strip()
    cleaned = _HASHTAGS.sub("", cleaned).strip()
    cleaned = _strip_emoji(cleaned).strip()
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    cleaned = cleaned if len(cleaned) > 3 else title

    # Build path context: domain + path (no query params)
    path_str = domain + path.rstrip("/") if path and path != "/" else domain

    return f"{cleaned} — {path_str}"


def ingest(entries: list[dict]) -> int:
    """
    entries: [{url, title, visit_time (unix int)}]
    Skips noisy pages, cleans titles, embeds and upserts to ChromaDB.
    """
    if not entries:
        return 0

    ids, docs, metas = [], [], []
    for e in entries:
        url   = e["url"]
        title = e.get("title") or ""
        domain = _domain(url)

        doc = _build_doc(url, title)
        if doc is None:
            continue  # skip noisy page

        # Clean title for display (strip emojis/hashtags)
        clean_title = _HASHTAGS.sub("", _strip_emoji(title)).strip()
        clean_title = re.sub(r"\s{2,}", " ", clean_title).strip() or title

        ids.append(f"{url}#{int(e.get('visit_time', 0))}")
        docs.append(doc)
        metas.append({
            "url":           url,
            "title":         clean_title,
            "domain":        domain,
            "visit_time":    int(e.get("visit_time", 0)),
            "model_version": MODEL_VERSION,
        })

    if not ids:
        return 0

    for i in range(0, len(docs), EMBED_BATCH_SIZE):
        batch_docs  = docs[i:i + EMBED_BATCH_SIZE]
        batch_ids   = ids[i:i + EMBED_BATCH_SIZE]
        batch_metas = metas[i:i + EMBED_BATCH_SIZE]
        vectors = embeddings.embed_texts(batch_docs)
        vectorstore.upsert(batch_ids, vectors, batch_docs, batch_metas)

    bm25_index.rebuild()
    return len(ids)
