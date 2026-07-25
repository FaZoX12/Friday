"""Tests du BrowserTool — résolution des sélecteurs de recherche par site."""

import pytest
from friday.tools.browser_tool import BrowserTool


class TestBrowserToolSearchSelectors:
    """Vérifie la résolution de sélecteur CSS par domaine (sans navigateur réel)."""

    def test_known_site_selectors(self):
        tool = BrowserTool()
        assert tool._resolve_search_selector("https://www.youtube.com/results") == "input#search"
        assert tool._resolve_search_selector("https://www.amazon.fr/") == "#twotabsearchtextbox"
        assert "sb_form_q" in tool._resolve_search_selector("https://www.bing.com/")

    def test_unknown_site_returns_none(self):
        tool = BrowserTool()
        assert tool._resolve_search_selector("https://example.com/") is None

    def test_validate_params(self):
        tool = BrowserTool()
        assert tool.validate_params({"action": "open_url"}) is True
        assert tool.validate_params({"action": "search_in_page"}) is True
        assert tool.validate_params({"action": "bogus"}) is False

    def test_get_page_info_none_without_page(self):
        tool = BrowserTool()
        assert tool.get_page_info() is None
