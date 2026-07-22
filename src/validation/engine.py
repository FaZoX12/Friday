"""Validation Engine - Vérifie chaque action."""

import logging
from typing import Any, Dict, Optional

from ..agent.interfaces import ScreenState, Task

logger = logging.getLogger(__name__)


class ValidationEngine:
    """Valide qu'une action a réellement fonctionné.

    Responsabilité unique : comparer l'état avant/après.
    """

    def __init__(self) -> None:
        pass

    def validate(
        self, 
        task: Task, 
        before_state: Optional[ScreenState], 
        after_state: ScreenState
    ) -> bool:
        """Valide qu'une action a produit l'effet attendu.

        Args:
            task: La tâche exécutée.
            before_state: État avant l'action.
            after_state: État après l'action.

        Returns:
            True si la validation passe, False sinon.
        """
        if before_state is None:
            logger.warning("Pas d'état avant pour validation")
            return True  # On ne peut pas valider sans référence

        # Logique de validation basique
        tool = task.tool_name or ""

        if "click" in tool:
            return self._validate_click(before_state, after_state)
        elif "write" in tool or "type" in tool:
            return self._validate_text(before_state, after_state, task)
        elif "open" in tool or "launch" in tool:
            return self._validate_window(before_state, after_state, task)

        # Par défaut, considérer comme valide
        return True

    def _validate_click(self, before: ScreenState, after: ScreenState) -> bool:
        """Valide un clic: l'écran doit avoir changé."""
        # Vérifier si la fenêtre active a changé ou si un nouvel élément est apparu
        before_title = (before.active_window or {}).get("title", "")
        after_title = (after.active_window or {}).get("title", "")

        if before_title != after_title:
            logger.info(f"Validation clic: fenêtre changée '{before_title}' -> '{after_title}'")
            return True

        # Vérifier si le nombre d'éléments a changé
        before_count = len(before.buttons) + len(before.texts)
        after_count = len(after.buttons) + len(after.texts)

        if after_count != before_count:
            logger.info(f"Validation clic: éléments changés {before_count} -> {after_count}")
            return True

        logger.warning("Validation clic: aucun changement détecté")
        return False

    def _validate_text(self, before: ScreenState, after: ScreenState, task: Task) -> bool:
        """Valide une saisie texte."""
        # Vérifier si le texte apparaît à l'écran
        text_to_find = task.tool_params.get("text", "")

        for text_info in after.texts:
            if text_to_find in text_info.get("content", ""):
                logger.info("Validation texte: texte trouvé à l'écran")
                return True

        logger.warning("Validation texte: texte non trouvé à l'écran")
        return False

    def _validate_window(self, before: ScreenState, after: ScreenState, task: Task) -> bool:
        """Valide l'ouverture d'une fenêtre."""
        expected = task.tool_params.get("name", "").lower()
        after_title = (after.active_window or {}).get("title", "").lower()

        if expected in after_title:
            logger.info(f"Validation fenêtre: '{expected}' trouvé dans '{after_title}'")
            return True

        # Chercher dans toutes les fenêtres
        for window in after.windows:
            if expected in window.get("title", "").lower():
                logger.info(f"Validation fenêtre: '{expected}' trouvé")
                return True

        logger.warning(f"Validation fenêtre: '{expected}' non trouvé")
        return False
