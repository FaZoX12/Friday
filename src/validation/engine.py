"""Validation Engine - Vérifie chaque action.

CORRECTION v2.4 — bug de dispatch découvert en creusant la race condition:
`validate()` routait vers `_validate_click` / `_validate_text` /
`_validate_window` en cherchant les sous-chaînes "click"/"write"/"type"/
"open"/"launch" DANS `task.tool_name`. Or `tool_name` vaut toujours "mouse",
"keyboard", "system", etc. — aucun de ces mots n'est un sous-mot de ces noms
d'outils. Concrètement: `_validate_window` (censé vérifier qu'une fenêtre
lancée par "system"/launch_program s'est bien ouverte) n'était JAMAIS
appelé, et validate() retombait silencieusement sur `return True`.
Autrement dit: la validation ne validait rien pour mouse/keyboard/system.

Le dispatch se fait désormais sur le COUPLE (tool_name, action) — action
étant lue dans task.tool_params["action"] — qui est l'information que les
outils utilisent réellement pour distinguer leurs comportements.

CORRECTION v2.2 (conservée): validation navigateur via le DOM
(BrowserTool.get_page_info()), indépendante de l'OCR/Tesseract.
"""

import logging
from typing import Any, Dict, Optional

from ..agent.interfaces import ScreenState, Task

logger = logging.getLogger(__name__)


class ValidationEngine:
    """Valide qu'une action a réellement fonctionné.

    Responsabilité unique : comparer l'état avant/après.
    """

    def __init__(self, browser_tool: Optional[Any] = None) -> None:
        self._browser_tool = browser_tool

    def set_browser_tool(self, browser_tool: Any) -> None:
        """Permet de câbler le BrowserTool après coup si besoin."""
        self._browser_tool = browser_tool

    def validate(
        self,
        task: Task,
        before_state: Optional[ScreenState],
        after_state: ScreenState
    ) -> bool:
        """Valide qu'une action a produit l'effet attendu."""
        tool = task.tool_name or ""
        action = (task.tool_params or {}).get("action", "")

        # ========== VALIDATION NAVIGATEUR (DOM, prioritaire) ==========
        if tool == "browser" and self._browser_tool is not None:
            return self._validate_browser(task)

        if before_state is None:
            logger.warning("Pas d'état avant pour validation")
            return True

        # ========== CORRECTION v2.4: dispatch sur (tool, action), pas sur
        # une sous-chaîne fragile de tool_name ==========
        if tool == "mouse" and action in ("click", "double_click", "right_click"):
            return self._validate_click(before_state, after_state)

        if tool == "keyboard" and action == "write":
            return self._validate_text(before_state, after_state, task)

        if tool == "system" and action == "launch_program":
            return self._validate_window(before_state, after_state, task)

        # Pas de critère de validation spécifique connu pour cette
        # combinaison (ex: keyboard.press, mouse.scroll, internet.search...)
        # -> on ne peut pas juger, on fait confiance au résultat de l'outil.
        return True

    def _validate_browser(self, task: Task) -> bool:
        """Valide une action navigateur via l'état réel de la page (DOM)."""
        action = task.tool_params.get("action", "")

        info = self._browser_tool.get_page_info()
        if info is None:
            if action == "close_browser":
                logger.info("Validation navigateur: aucune page ouverte, ce qui est le résultat attendu pour 'close_browser'. Succès.")
                return True
            logger.warning("Validation navigateur: aucune page ouverte à vérifier")
            return False

        current_url = info.get("url", "").lower()
        current_title = info.get("title", "").lower()

        if action == "open_url":
            expected_url = task.tool_params.get("url", "").lower()
            expected_domain = self._extract_domain(expected_url)
            if expected_domain and expected_domain in current_url:
                logger.info(f"Validation navigateur: domaine '{expected_domain}' confirmé")
                return True
            
            # Fallback pour les redirections courantes (ex: mail.google.com -> workspace.google.com/gmail)
            domain_parts = expected_domain.split('.')
            if len(domain_parts) >= 2:
                base_domain = f"{domain_parts[-2]}.{domain_parts[-1]}"
                if base_domain in current_url:
                    logger.info(f"Validation navigateur: domaine de base '{base_domain}' confirmé (redirection acceptée)")
                    return True

            logger.warning(
                f"Validation navigateur: domaine attendu '{expected_domain}' "
                f"absent de l'URL courante '{current_url}'"
            )
            return False

        if action in ("search", "search_in_page"):
            query = task.tool_params.get("query", "").lower().strip()
            if not query:
                return True
            query_words = [w for w in query.split() if len(w) > 2]
            if not query_words:
                return True
            hit = any(w in current_title or w in current_url for w in query_words)
            if hit:
                logger.info(
                    f"Validation navigateur: requête '{query}' reflétée dans "
                    f"le titre/URL courant"
                )
                return True
            logger.warning(
                f"Validation navigateur: requête '{query}' non retrouvée dans "
                f"titre='{current_title}' / url='{current_url}'"
            )
            return False

        return True

    @staticmethod
    def _extract_domain(url: str) -> str:
        """Extrait un fragment de domaine exploitable d'une URL (best-effort)."""
        cleaned = url.replace("https://", "").replace("http://", "").replace("www.", "")
        return cleaned.split("/")[0] if cleaned else ""

    def _validate_click(self, before: ScreenState, after: ScreenState) -> bool:
        """Valide un clic: l'écran doit avoir changé."""
        before_title = (before.active_window or {}).get("title", "")
        after_title = (after.active_window or {}).get("title", "")

        if before_title != after_title:
            logger.info(f"Validation clic: fenêtre changée '{before_title}' -> '{after_title}'")
            return True

        before_count = len(before.buttons) + len(before.texts)
        after_count = len(after.buttons) + len(after.texts)

        if after_count != before_count:
            logger.info(f"Validation clic: éléments changés {before_count} -> {after_count}")
            return True

        logger.warning("Validation clic: aucun changement détecté")
        return False

    def _validate_text(self, before: ScreenState, after: ScreenState, task: Task) -> bool:
        """Valide une saisie texte."""
        text_to_find = task.tool_params.get("text", "")

        for text_info in after.texts:
            if text_to_find in text_info.get("content", ""):
                logger.info("Validation texte: texte trouvé à l'écran")
                return True

        logger.warning("Validation texte: texte non trouvé à l'écran")
        return False

    def _validate_window(self, before: ScreenState, after: ScreenState, task: Task) -> bool:
        """Valide l'ouverture d'une fenêtre (system / launch_program)."""
        expected = task.tool_params.get(
            "name", task.tool_params.get("program", task.tool_params.get("app", ""))
        )

        if not expected:
            logger.warning("Validation fenêtre: aucun nom de fenêtre attendu fourni (valeur vide)")
            return False
            
        if task.tool_params.get("_embedded_hwnd"):
            logger.info("Validation fenêtre: l'application a été encapsulée dans la Sandbox. Validation immédiate.")
            return True
            
        # 1. Rendre le nom attendu insensible à la casse et sans extension
        expected_lower = expected.lower().strip()
        if expected_lower.endswith('.exe'):
            expected_lower = expected_lower[:-4]

        # 2. Vérification EXHAUSTIVE via l'OS (toutes les fenêtres)
        try:
            import pyautogui
            all_windows = pyautogui.getAllWindows()
            for w in all_windows:
                if w.title:
                    win_title = w.title.lower()
                    if expected_lower in win_title:
                        logger.info(f"Validation fenêtre: '{expected}' trouvé dans '{w.title}'")
                        return True
        except Exception as e:
            logger.warning(f"Validation fenêtre: erreur pyautogui ({e}), fallback sur ScreenState")
            
            # Fallback sur l'état de l'écran capturé (ScreenState)
            after_title = (after.active_window or {}).get("title", "").lower()
            if expected_lower in after_title:
                logger.info(f"Validation fenêtre (fallback): '{expected}' trouvé dans la fenêtre active '{after_title}'")
                return True

            for window in after.windows:
                win_title = window.get("title", "").lower()
                if expected_lower in win_title:
                    logger.info(f"Validation fenêtre (fallback): '{expected}' trouvé dans '{win_title}'")
                    return True

        logger.warning(f"Validation fenêtre: '{expected}' non trouvé (pour l'instant)")
        return False
