"""Browser Tool - Navigation web via Playwright.

CORRECTION v2.2 — fin du "raccourci Google":
L'action `search` existante ouvrait TOUJOURS une recherche Google générique,
même quand une page précise (YouTube, Amazon...) était déjà ouverte. Résultat:
"cherche Squeezie sur YouTube" finissait en recherche Google de "Squeezie"
au lieu d'utiliser la barre de recherche YouTube.

Nouvelle action `search_in_page`: utilise le DOM via Playwright (et non des
coordonnées pixel + mouse/keyboard, qui seraient fragiles) pour localiser la
barre de recherche de la page ACTUELLEMENT OUVERTE, y taper la requête et
valider. C'est le bon niveau d'abstraction pour du "computer use" dans un
navigateur: le DOM est plus fiable que la vision quand il est disponible.

`search` (Google générique) reste disponible mais ne doit être utilisée par
le planner QUE si aucun site précis n'a été demandé — voir prompts/planner.md.
"""

import logging
import re
from typing import Any, Dict, Optional

from ..agent.interfaces import ExecutionResult, RiskLevel
from .base_tool import BaseTool

logger = logging.getLogger(__name__)

# Sélecteurs CSS connus pour la barre de recherche des sites les plus courants.
# Clé = sous-chaîne à chercher dans l'URL courante (page.url).
SITE_SEARCH_SELECTORS: Dict[str, str] = {
    "youtube.com": "input#search",
    "google.": "textarea[name='q'], input[name='q']",
    "amazon.": "#twotabsearchtextbox",
    "bing.com": "#sb_form_q",
    "duckduckgo.com": "input[name='q']",
    "github.com": "input[name='q'], input[placeholder*='Search' i]",
}

# Sélecteurs génériques essayés si le domaine n'est pas reconnu ci-dessus,
# dans l'ordre. Couvre la majorité des sites qui respectent les conventions
# d'accessibilité (role=search, input[type=search], etc.).
GENERIC_SEARCH_SELECTORS = [
    "input[type='search']",
    "[role='search'] input",
    "input[aria-label*='search' i]",
    "input[placeholder*='search' i]",
    "input[name='q']",
]


class BrowserTool(BaseTool):
    """Outil de navigation web.

    Actions: open_url, search (Google générique), search_in_page (site déjà
    ouvert), get_content.
    Niveau de risque: MEDIUM.
    """

    name = "browser"
    description = (
        "Navigation web: ouvrir URL, recherche Google générique, recherche "
        "DANS une page déjà ouverte (search_in_page), contenu page"
    )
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
        elif action == "search_in_page":
            return self._search_in_page(params)
        elif action == "get_content":
            return self._get_content(params)
        else:
            return ExecutionResult.failure_result(
                "UNKNOWN_ACTION", "", f"Action navigateur inconnue: {action}"
            )

    def _ensure_browser(self) -> None:
        """Lance Playwright/Chromium si ce n'est pas déjà fait."""
        if self._playwright is None:
            from playwright.sync_api import sync_playwright

            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(headless=False)
            self._page = self._browser.new_page()

    def _open_url(self, params: Dict[str, Any]) -> ExecutionResult:
        url = params.get("url", "")

        try:
            self._ensure_browser()
            self._page.goto(url, wait_until="domcontentloaded")
            title = self._page.title()

            logger.info(f"Page ouverte: {title} ({self._page.url})")
            return ExecutionResult.success_result(
                "PAGE_OPENED", "", {"url": self._page.url, "title": title}
            )

        except ImportError:
            logger.warning("Playwright non installé, utilisation de webbrowser")
            import webbrowser
            webbrowser.open(url)
            return ExecutionResult.success_result("BROWSER_OPENED", "", {"url": url})
        except Exception as e:
            return ExecutionResult.failure_result("BROWSER_ERROR", "", str(e))

    def _search(self, params: Dict[str, Any]) -> ExecutionResult:
        """Recherche Google GÉNÉRIQUE.

        À utiliser uniquement quand aucun site précis n'est visé. Pour
        rechercher DANS un site déjà ouvert (YouTube, Amazon...), utiliser
        `search_in_page` — sinon on retombe dans le bug du raccourci Google.
        """
        query = params.get("query", "")
        search_url = f"https://www.google.com/search?q={query.replace(' ', '+')}"
        return self._open_url({"url": search_url})

    def _resolve_search_selector(self, current_url: str) -> Optional[str]:
        """Retourne le sélecteur CSS connu pour le domaine courant, si connu."""
        for domain_fragment, selector in SITE_SEARCH_SELECTORS.items():
            if domain_fragment in current_url:
                return selector
        return None

    def _find_search_locator(self):
        """Trouve la barre de recherche de la page courante (sélecteur connu
        puis sélecteurs génériques), ou None si introuvable."""
        current_url = self._page.url
        candidates = []

        known = self._resolve_search_selector(current_url)
        if known:
            candidates.append(known)
        candidates.extend(GENERIC_SEARCH_SELECTORS)

        for selector in candidates:
            try:
                locator = self._page.locator(selector).first
                if locator.count() > 0:
                    return locator, selector
            except Exception:
                continue
        return None, None

    def _search_in_page(self, params: Dict[str, Any]) -> ExecutionResult:
        """Recherche DANS la page actuellement ouverte (via le DOM).

        Corrige le bug: ne construit jamais une URL Google, tape réellement
        la requête dans la barre de recherche du site déjà chargé.
        """
        query = params.get("query", "")

        if self._page is None:
            return ExecutionResult.failure_result(
                "NO_PAGE", "",
                "Aucune page ouverte — utilise d'abord 'open_url' pour ouvrir le site"
            )

        if not query:
            return ExecutionResult.failure_result(
                "MISSING_QUERY", "", "Paramètre 'query' manquant"
            )

        try:
            locator, selector_used = self._find_search_locator()

            if locator is None:
                return ExecutionResult.failure_result(
                    "SEARCH_BOX_NOT_FOUND", "",
                    f"Impossible de localiser la barre de recherche sur {self._page.url}"
                )

            locator.click()
            locator.fill(query)
            locator.press("Enter")

            try:
                self._page.wait_for_load_state("domcontentloaded", timeout=8000)
            except Exception:
                pass  # certains sites (SPA) ne déclenchent pas de navigation classique

            title = self._page.title()
            logger.info(
                f"Recherche '{query}' effectuée dans la page via sélecteur "
                f"'{selector_used}' -> {self._page.url}"
            )

            return ExecutionResult.success_result(
                "SEARCH_IN_PAGE_SUCCESS", "",
                {"query": query, "title": title, "url": self._page.url, "selector": selector_used}
            )

        except Exception as e:
            return ExecutionResult.failure_result("SEARCH_IN_PAGE_ERROR", "", str(e))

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

    def get_page_info(self) -> Optional[Dict[str, str]]:
        """Retourne l'état actuel de la page (utilisé par ValidationEngine).

        Évite de dépendre de l'OCR (Tesseract) pour valider une action
        navigateur: on interroge directement Playwright.
        """
        if self._page is None:
            return None
        try:
            return {"url": self._page.url, "title": self._page.title()}
        except Exception:
            return None

    def validate_params(self, params: Dict[str, Any]) -> bool:
        action = params.get("action", "")
        valid_actions = ["open_url", "search", "search_in_page", "get_content"]
        return action in valid_actions

    def close(self) -> None:
        """Ferme le navigateur proprement."""
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()
