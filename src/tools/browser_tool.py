"""Browser Tool - Navigation web via Playwright (API Async).

CORRECTION v3.0 — Migration totale vers l'API Async Playwright:
L'ancienne implémentation utilisait `playwright.sync_api` qui crashait dès
qu'un event loop asyncio existait sur le thread appelant (edge-tts, etc.)
avec l'erreur: "It looks like you are using Playwright Sync API inside the
asyncio loop."

Nouvelle architecture:
- Un event loop asyncio DÉDIÉ tourne dans un thread isolé (`_loop_thread`).
- Toutes les opérations Playwright sont des coroutines `async` exécutées sur
  ce loop via `asyncio.run_coroutine_threadsafe()`.
- L'interface publique `execute()` reste SYNCHRONE (compatible avec
  `ExecutionEngine` et le Protocol `Tool`).
- Playwright tourne toujours sur le même thread (requis par Playwright).
- Aucun conflit possible avec un event loop sur le thread appelant.

L'action `search_in_page` (v2.2) est conservée intacte.
"""

import asyncio
import logging
import os
import threading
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
    """Outil de navigation web (Playwright Async).

    Actions: open_url, search (Google générique), search_in_page (site déjà
    ouvert), get_content, close_browser.
    Niveau de risque: MEDIUM.

    Architecture thread-safe: un event loop asyncio isolé dans un thread dédié
    gère toutes les opérations Playwright. L'interface publique reste sync.
    """

    name = "browser"
    description = (
        "Navigation web: ouvrir URL, recherche Google générique, recherche "
        "DANS une page déjà ouverte (search_in_page), contenu page, fermer (close_browser)"
    )
    risk_level = RiskLevel.MEDIUM

    def __init__(self) -> None:
        super().__init__()
        self._playwright: Optional[Any] = None
        self._browser: Optional[Any] = None
        self._page: Optional[Any] = None

        # Event loop dédié dans un thread isolé pour Playwright
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._loop_thread: Optional[threading.Thread] = None
        self._loop_ready = threading.Event()
        self._start_dedicated_loop()

    # ========================== EVENT LOOP DÉDIÉ ==========================

    def _start_dedicated_loop(self) -> None:
        """Démarre un event loop asyncio dans un thread daemon dédié.

        Ce loop est utilisé exclusivement pour les opérations Playwright.
        Il tourne indéfiniment jusqu'à ce que close() soit appelé.
        """
        def _run_loop() -> None:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            self._loop_ready.set()
            self._loop.run_forever()

        self._loop_thread = threading.Thread(
            target=_run_loop,
            name="playwright-async-loop",
            daemon=True,
        )
        self._loop_thread.start()
        self._loop_ready.wait()  # Attend que le loop soit prêt

    def _run_async(self, coro) -> Any:
        """Soumet une coroutine au loop dédié et attend le résultat (bloquant).

        Permet à `_execute_impl` (sync) d'appeler des méthodes async Playwright
        sans conflit avec un éventuel event loop sur le thread appelant.
        """
        if self._loop is None or self._loop.is_closed():
            raise RuntimeError("Le loop Playwright dédié n'est pas actif")
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return future.result(timeout=60)  # Timeout de sécurité 60s

    # ========================== DISPATCH SYNC → ASYNC ==========================

    def _execute_impl(self, params: Dict[str, Any]) -> ExecutionResult:
        action = params.get("action", "open_url")

        if action == "open_url":
            return self._run_async(self._open_url_async(params))
        elif action == "search":
            return self._run_async(self._search_async(params))
        elif action == "search_in_page":
            return self._run_async(self._search_in_page_async(params))
        elif action == "get_content":
            return self._run_async(self._get_content_async(params))
        elif action == "close_browser":
            return self._run_async(self._close_browser_action_async(params))
        elif action == "click":
            return self._run_async(self._click_async(params))
        elif action == "scroll":
            return self._run_async(self._scroll_async(params))
        elif action == "go_back":
            return self._run_async(self._go_back_async(params))
        else:
            return ExecutionResult.failure_result(
                "UNKNOWN_ACTION", "", f"Action navigateur inconnue: {action}"
            )

    # ========================== BROWSER LIFECYCLE (ASYNC) ==========================

    async def _ensure_browser_async(self) -> None:
        """Lance Playwright/Chromium si ce n'est pas déjà fait (async)."""
        needs_init = False
        if self._playwright is None:
            needs_init = True
        else:
            try:
                if self._page and self._page.is_closed:
                    logger.info("Page Playwright fermée détectée, réouverture d'une nouvelle page.")
                    self._page = await self._browser.new_page()
                # Test de connexion rapide
                _ = self._browser.pages
            except Exception as e:
                logger.warning(f"Contexte Playwright mort détecté ({type(e).__name__}). Réinitialisation complète.")
                needs_init = True

        if needs_init:
            try:
                if self._playwright:
                    await self._playwright.stop()
            except Exception:
                pass

            from playwright.async_api import async_playwright

            self._playwright = await async_playwright().start()
            user_data_dir = os.path.join(
                os.environ.get("LOCALAPPDATA", ""), "FridayV2_Playwright"
            )
            self._browser = await self._playwright.chromium.launch_persistent_context(
                user_data_dir,
                headless=False,
                args=["--disable-blink-features=AutomationControlled"],
            )
            self._page = (
                self._browser.pages[0]
                if self._browser.pages
                else await self._browser.new_page()
            )

    # ========================== ACTIONS (ASYNC) ==========================

    async def _open_url_async(self, params: Dict[str, Any]) -> ExecutionResult:
        url = params.get("url", "")

        try:
            await self._ensure_browser_async()
            await self._page.goto(url, wait_until="domcontentloaded")
            title = await self._page.title()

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
            error_msg = str(e) or "Erreur de navigation (Timeout ou page invalide)"
            if "target page, context or browser has been closed" in error_msg.lower():
                logger.error("Session Playwright morte ou dé-synchronisée. Purge pour le prochain essai.")
                self._playwright = None
                self._browser = None
                self._page = None
            return ExecutionResult.failure_result("BROWSER_ERROR", "", error_msg)

    async def _search_async(self, params: Dict[str, Any]) -> ExecutionResult:
        """Recherche Google avec approche 100% humaine (anti-bot).

        Ouvre google.com puis tape la requête via _search_in_page_async.
        """
        query = params.get("query", "")
        if not query:
            return ExecutionResult.failure_result("MISSING_QUERY", "", "Requête manquante")

        logger.info(f"Recherche globale humaine pour: {query}")

        # 1. Ouvrir Google
        res = await self._open_url_async({"url": "https://www.google.com"})
        if not res.success:
            return res

        # 2. Chercher dans la page Google (le sélecteur est connu)
        return await self._search_in_page_async({"query": query})

    def _resolve_search_selector(self, current_url: str) -> Optional[str]:
        """Retourne le sélecteur CSS connu pour le domaine courant, si connu."""
        for domain_fragment, selector in SITE_SEARCH_SELECTORS.items():
            if domain_fragment in current_url:
                return selector
        return None

    async def _find_search_locator_async(self):
        """Trouve la barre de recherche de la page courante (sélecteurs sémantiques 
        natifs puis sélecteurs génériques), ou None si introuvable."""
        import re
        current_url = self._page.url
        
        # 0. Tentative de trouver d'abord un bouton "loupe" si la barre est cachée
        try:
            search_btn = self._page.get_by_role("button", name=re.compile(r"search|recherche|chercher", re.IGNORECASE)).first
            if await search_btn.count() > 0 and await search_btn.is_visible():
                await search_btn.click(timeout=1000)
                await self._page.wait_for_timeout(500)
        except Exception:
            pass

        # 1. API Sémantique de Playwright (Très robuste)
        try:
            loc = self._page.get_by_role("searchbox").first
            if await loc.count() > 0 and await loc.is_visible():
                return loc, "playwright:role=searchbox"
        except Exception:
            pass
            
        try:
            loc = self._page.get_by_placeholder(re.compile(r"search|recherche|chercher", re.IGNORECASE)).first
            if await loc.count() > 0 and await loc.is_visible():
                return loc, "playwright:placeholder"
        except Exception:
            pass

        # 2. Fallbacks CSS
        candidates = []
        known = self._resolve_search_selector(current_url)
        if known:
            candidates.append(known)
        
        candidates.extend([
            "input[type='search']",
            "[role='search'] input",
            "input[aria-label*='search' i]",
            "input[aria-label*='recherche' i]",
            "input[placeholder*='search' i]",
            "input[placeholder*='recherche' i]",
            "input[name='q']",
            "input[name='query']",
            "input[name='search']",
            ".search-input",
            ".searchBar input",
            "input#searchInput",
            "input#search",
            "form[role='search'] input[type='text']",
            "input[type='text']" # Fallback ultime
        ])

        for selector in candidates:
            try:
                locator = self._page.locator(selector)
                count = await locator.count()
                for i in range(count):
                    loc = locator.nth(i)
                    if await loc.is_visible():
                        box = await loc.bounding_box()
                        if box and box['width'] > 10 and box['height'] > 10:
                            return loc, selector
            except Exception:
                continue
        return None, None

    async def _search_in_page_async(self, params: Dict[str, Any]) -> ExecutionResult:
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
            locator, selector_used = await self._find_search_locator_async()

            if locator is None:
                return ExecutionResult.failure_result(
                    "SEARCH_BOX_NOT_FOUND", "",
                    f"Impossible de localiser la barre de recherche sur {self._page.url}"
                )

            await locator.click()
            await locator.fill(query)
            await locator.press("Enter")

            try:
                await self._page.wait_for_load_state("domcontentloaded", timeout=8000)
            except Exception:
                pass  # certains sites (SPA) ne déclenchent pas de navigation classique

            title = await self._page.title()
            logger.info(
                f"Recherche '{query}' effectuée dans la page via sélecteur "
                f"'{selector_used}' -> {self._page.url}"
            )

            return ExecutionResult.success_result(
                "SEARCH_IN_PAGE_SUCCESS", "",
                {"query": query, "title": title, "url": self._page.url, "selector": selector_used}
            )

        except Exception as e:
            error_msg = str(e)
            if "target page, context or browser has been closed" in error_msg.lower():
                logger.error("Session Playwright morte pendant search_in_page. Purge pour le prochain essai.")
                self._playwright = None
                self._browser = None
                self._page = None
            return ExecutionResult.failure_result("SEARCH_IN_PAGE_ERROR", "", error_msg)

    async def _get_content_async(self, params: Dict[str, Any]) -> ExecutionResult:
        if self._page is None:
            return ExecutionResult.failure_result("NO_PAGE", "", "Aucune page ouverte")

        try:
            content = await self._page.content()
            title = await self._page.title()
            
            text_content = await self._page.evaluate("document.body.innerText")
            text_content = text_content[:15000] if text_content else ""

            return ExecutionResult.success_result(
                "CONTENT_EXTRACTED", "",
                {"title": title, "content": text_content, "content_length": len(content)}
            )
        except Exception as e:
            return ExecutionResult.failure_result("EXTRACTION_ERROR", "", str(e))

    async def _close_browser_action_async(self, params: Dict[str, Any]) -> ExecutionResult:
        """Action LLM pour fermer le navigateur."""
        try:
            if self._browser:
                await self._browser.close()
            self._browser = None
            self._page = None
            logger.info("Navigateur Playwright fermé suite à la demande de l'agent (fermeture rapide).")
            return ExecutionResult.success_result("BROWSER_CLOSED", "", "Navigateur fermé avec succès")
        except Exception as e:
            return ExecutionResult.failure_result("CLOSE_ERROR", "", str(e))

    async def _click_async(self, params: Dict[str, Any]) -> ExecutionResult:
        if self._page is None:
            return ExecutionResult.failure_result("NO_PAGE", "", "Aucune page ouverte")
        
        text = params.get("text", "")
        selector = params.get("selector", "")
        
        try:
            if selector:
                await self._page.locator(selector).first.click(timeout=5000)
                target = f"sélecteur '{selector}'"
            elif text:
                import re
                await self._page.get_by_text(re.compile(text, re.IGNORECASE)).first.click(timeout=5000)
                target = f"texte '{text}'"
            else:
                return ExecutionResult.failure_result("MISSING_TARGET", "", "Paramètre 'text' ou 'selector' manquant pour le clic")
            
            try:
                await self._page.wait_for_load_state("domcontentloaded", timeout=5000)
            except Exception:
                pass
            
            title = await self._page.title()
            return ExecutionResult.success_result("CLICK_SUCCESS", "", {"action": "click", "target": target, "url": self._page.url, "title": title})
        except Exception as e:
            return ExecutionResult.failure_result("CLICK_ERROR", "", f"Erreur lors du clic sur {text or selector}: {str(e)}")

    async def _scroll_async(self, params: Dict[str, Any]) -> ExecutionResult:
        if self._page is None:
            return ExecutionResult.failure_result("NO_PAGE", "", "Aucune page ouverte")
        
        try:
            await self._page.evaluate("window.scrollBy(0, window.innerHeight * 0.8)")
            await self._page.wait_for_timeout(1000)
            return ExecutionResult.success_result("SCROLL_SUCCESS", "", "Page défilée vers le bas")
        except Exception as e:
            return ExecutionResult.failure_result("SCROLL_ERROR", "", str(e))

    async def _go_back_async(self, params: Dict[str, Any]) -> ExecutionResult:
        if self._page is None:
            return ExecutionResult.failure_result("NO_PAGE", "", "Aucune page ouverte")
        
        try:
            await self._page.go_back(wait_until="domcontentloaded", timeout=5000)
            title = await self._page.title()
            return ExecutionResult.success_result("GO_BACK_SUCCESS", "", {"url": self._page.url, "title": title})
        except Exception as e:
            return ExecutionResult.failure_result("GO_BACK_ERROR", "", str(e))


    # ========================== UTILITAIRES ==========================

    def get_page_info(self) -> Optional[Dict[str, str]]:
        """Retourne l'état actuel de la page (utilisé par ValidationEngine).

        Évite de dépendre de l'OCR (Tesseract) pour valider une action
        navigateur: on interroge directement Playwright.
        """
        if self._page is None:
            return None
        try:
            return self._run_async(self._get_page_info_async())
        except Exception:
            return None

    async def _get_page_info_async(self) -> Optional[Dict[str, str]]:
        """Version async de get_page_info."""
        if self._page is None:
            return None
        try:
            title = await self._page.title()
            return {"url": self._page.url, "title": title}
        except Exception:
            return None

    def validate_params(self, params: Dict[str, Any]) -> bool:
        action = params.get("action", "")
        valid_actions = ["open_url", "search", "search_in_page", "get_content", "close_browser", "click", "scroll", "go_back"]
        return action in valid_actions

    def close(self) -> None:
        """Ferme le navigateur et le loop dédié proprement."""
        try:
            if self._browser or self._playwright:
                self._run_async(self._close_async())
        except Exception as e:
            logger.warning(f"Erreur fermeture Playwright: {e}")

        # Arrêter le loop dédié
        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._loop_thread and self._loop_thread.is_alive():
            self._loop_thread.join(timeout=5.0)

    async def _close_async(self) -> None:
        """Ferme le navigateur proprement (async)."""
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        self._browser = None
        self._playwright = None
        self._page = None
