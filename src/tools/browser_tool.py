"""Browser Tool - Navigation web via Playwright."""

import logging
from typing import Any, Dict, Optional

from ..agent.interfaces import ExecutionResult, RiskLevel
from .base_tool import BaseTool

logger = logging.getLogger(__name__)


class BrowserTool(BaseTool):
    """Outil de navigation web.

    Actions: open_url, search, get_page_content.
    Niveau de risque: MEDIUM.
    """

    name = "browser"
    description = "Navigation web: ouvrir URL, recherche, contenu page"
    risk_level = RiskLevel.MEDIUM

    def __init__(self) -> None:
        super().__init__()
        self._playwright: Optional[Any] = None
        self._browser: Optional[Any] = None
        self._page: Optional[Any] = None

    def _execute_impl(self, params: Dict[str, Any]) -> ExecutionResult:
        action = params.get("action", "open_url")

        if action == "open_url":
            return self._open_url(params)
        elif action == "search":
            return self._search(params)
        elif action == "get_content":
            return self._get_content(params)
        else:
            return ExecutionResult.failure_result(
                "UNKNOWN_ACTION", "", f"Action navigateur inconnue: {action}"
            )

    def _open_url(self, params: Dict[str, Any]) -> ExecutionResult:
        url = params.get("url", "")

        try:
            from playwright.sync_api import sync_playwright

            if self._playwright is None:
                self._playwright = sync_playwright().start()
                self._browser = self._playwright.chromium.launch(headless=False)
                self._page = self._browser.new_page()

            self._page.goto(url)
            title = self._page.title()

            logger.info(f"Page ouverte: {title}")
            return ExecutionResult.success_result(
                "PAGE_OPENED", "", {"url": url, "title": title}
            )

        except ImportError:
            logger.warning("Playwright non installé, utilisation de webbrowser")
            import webbrowser
            webbrowser.open(url)
            return ExecutionResult.success_result("BROWSER_OPENED", "", {"url": url})
        except Exception as e:
            return ExecutionResult.failure_result("BROWSER_ERROR", "", str(e))

    def _search(self, params: Dict[str, Any]) -> ExecutionResult:
        query = params.get("query", "")
        search_url = f"https://www.google.com/search?q={query.replace(' ', '+')}"
        return self._open_url({"url": search_url})

    def _get_content(self, params: Dict[str, Any]) -> ExecutionResult:
        if self._page is None:
            return ExecutionResult.failure_result("NO_PAGE", "", "Aucune page ouverte")

        try:
            content = self._page.content()
            title = self._page.title()

            return ExecutionResult.success_result(
                "CONTENT_EXTRACTED", "", 
                {"title": title, "content_length": len(content)}
            )
        except Exception as e:
            return ExecutionResult.failure_result("EXTRACTION_ERROR", "", str(e))

    def validate_params(self, params: Dict[str, Any]) -> bool:
        action = params.get("action", "")
        valid_actions = ["open_url", "search", "get_content"]
        return action in valid_actions

    def close(self) -> None:
        """Ferme le navigateur proprement."""
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()
