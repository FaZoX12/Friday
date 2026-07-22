"""Goal Manager - Transforme une demande en objectif clair."""

import logging
import uuid
from typing import Any, Dict

from .interfaces import Goal

logger = logging.getLogger(__name__)


class GoalManager:
    """Transforme une demande naturelle en objectif immuable.

    Responsabilité unique : créer et gérer les Goals.
    Ne prend aucune décision d'exécution.
    """

    def __init__(self) -> None:
        self._current_goal: Goal | None = None

    def create_goal(self, user_request: str, metadata: Dict[str, Any] | None = None) -> Goal:
        """Crée un nouveau Goal à partir d'une demande utilisateur.

        Args:
            user_request: Demande naturelle de l'utilisateur.
            metadata: Métadonnées additionnelles.

        Returns:
            Goal immuable représentant l'objectif.

        Example:
            >>> gm = GoalManager()
            >>> goal = gm.create_goal("Ouvre Discord et envoie Bonjour à Paul")
            >>> goal.description
            'Ouvre Discord et envoie Bonjour à Paul'
        """
        goal = Goal(
            id=str(uuid.uuid4())[:8],
            description=user_request.strip(),
            metadata=metadata or {},
        )
        self._current_goal = goal
        logger.info(f"Goal créé: {goal.id} - {goal.description}")
        return goal

    def get_current_goal(self) -> Goal | None:
        """Retourne le Goal actif."""
        return self._current_goal

    def clear_goal(self) -> None:
        """Efface le Goal actif."""
        self._current_goal = None
        logger.info("Goal effacé")
