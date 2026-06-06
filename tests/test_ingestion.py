"""
Unit tests for the ingestion pipeline's document-building logic.

These test _build_doc in isolation — no server, no ChromaDB, no embeddings.
Each test covers a specific edge case that the ingestion pipeline must handle.
"""

import pytest
from pipelines.ingestion import _build_doc


# ── Search query extraction ───────────────────────────────────────────────────

class TestSearchQueryExtraction:
    """Search URLs should produce 'Searched <Site> for: <query>' documents."""

    def test_youtube_search(self):
        doc = _build_doc(
            "https://www.youtube.com/results?search_query=pytorch+tutorial",
            "YouTube",
        )
        assert doc == "Searched Youtube for: pytorch tutorial"

    def test_google_search(self):
        doc = _build_doc(
            "https://www.google.com/search?q=land+rover+autobiography+price",
            "Google",
        )
        assert doc == "Searched Google for: land rover autobiography price"

    def test_bing_search(self):
        doc = _build_doc(
            "https://www.bing.com/search?q=fastapi+tutorial",
            "Bing",
        )
        assert doc == "Searched Bing for: fastapi tutorial"

    def test_amazon_search(self):
        doc = _build_doc(
            "https://www.amazon.com/s?k=mechanical+keyboard",
            "Amazon",
        )
        assert doc == "Searched Amazon for: mechanical keyboard"

    def test_duckduckgo_search(self):
        doc = _build_doc(
            "https://duckduckgo.com/?q=chromadb+python",
            "DuckDuckGo",
        )
        assert doc == "Searched Duckduckgo for: chromadb python"

    def test_trivial_search_skipped(self):
        """Searching for 'youtube' on Google should be skipped — no signal."""
        doc = _build_doc("https://www.google.com/search?q=youtube", "Google")
        assert doc is None

    def test_trivial_youtube_self_search_skipped(self):
        """Searching for 'youtube' on YouTube should be skipped."""
        doc = _build_doc(
            "https://www.youtube.com/results?search_query=youtube",
            "YouTube",
        )
        assert doc is None


# ── Noisy pages that should be skipped ───────────────────────────────────────

class TestSkippedPages:
    """Pages that add no signal should return None."""

    def test_login_page_skipped(self):
        assert _build_doc("https://example.com/login", "Sign In") is None

    def test_signin_page_skipped(self):
        assert _build_doc("https://example.com/signin", "Log In") is None

    def test_404_page_skipped(self):
        assert _build_doc("https://example.com/missing", "404") is None

    def test_generic_youtube_homepage_skipped(self):
        assert _build_doc("https://www.youtube.com/", "YouTube") is None

    def test_generic_google_homepage_skipped(self):
        assert _build_doc("https://www.google.com/", "Google") is None

    def test_new_tab_skipped(self):
        assert _build_doc("chrome://newtab/", "New Tab") is None

    def test_chrome_internal_skipped(self):
        assert _build_doc("chrome://settings/", "Settings") is None

    def test_chrome_extension_page_skipped(self):
        assert _build_doc("chrome-extension://abc123/popup.html", "Extension") is None

    def test_redirect_domain_skipped(self):
        assert _build_doc("https://bit.ly/3xAbc", "Redirecting...") is None

    def test_tco_redirect_skipped(self):
        assert _build_doc("https://t.co/abc123", "Twitter redirect") is None


# ── Title cleaning for regular pages ─────────────────────────────────────────

class TestTitleCleaning:
    """Regular pages should have clean, normalized titles."""

    def test_site_name_suffix_stripped(self):
        doc = _build_doc(
            "https://docs.python.org/3/library/asyncio.html",
            "asyncio — Event Loop — Python 3.11 documentation",
        )
        assert doc is not None
        assert "Python 3.11 documentation" not in doc
        assert "asyncio" in doc

    def test_pipe_suffix_stripped(self):
        doc = _build_doc(
            "https://example.com/article",
            "How RAG Works | TechBlog",
        )
        assert doc is not None
        assert "TechBlog" not in doc
        assert "How RAG Works" in doc

    def test_emoji_stripped(self):
        doc = _build_doc(
            "https://example.com/blog",
            "My Thoughts on AI 🤖🔥",
        )
        assert doc is not None
        assert "🤖" not in doc
        assert "🔥" not in doc

    def test_hashtags_stripped(self):
        doc = _build_doc(
            "https://example.com/video",
            "Building RAG Systems #AI #LLM #trending",
        )
        assert doc is not None
        assert "#AI" not in doc
        assert "#LLM" not in doc

    def test_domain_included_in_doc(self):
        """Output should include the domain so the LLM knows where it came from."""
        doc = _build_doc(
            "https://arxiv.org/abs/2005.11401",
            "RAG: Retrieval-Augmented Generation",
        )
        assert doc is not None
        assert "arxiv.org" in doc

    def test_meaningful_page_returns_doc(self):
        doc = _build_doc(
            "https://pytorch.org/tutorials/beginner/basics/intro.html",
            "Introduction to PyTorch - PyTorch Tutorials",
        )
        assert doc is not None
        assert "Introduction to PyTorch" in doc
