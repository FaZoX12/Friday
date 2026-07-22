"""Working Memory - Mémoire temporaire de session."""

import logging
from typing import Any, Dict, List, Optional

from ..agent.interfaces import MemoryRepository

logger = logging.getLogger(__name__)


class WorkingMemory(MemoryRepository):
    """Mémoire temporaire d'une session.

    Disparaît à la fin de la tâche.
    Contient: objectif, plan, étape actuelle, ScreenState, résultats, erreurs.
    """

    def __init__(self) -> None:
        self._data: Dict[str, Any] = {}
        self._history: List[str] = []

    def get(self, key: str) -> Optional[Any]:
        """Récupère une valeur."""
        return self._data.get(key)

    def set(self, key: str, value: Any) -> None:
        """Définit une valeur."""
        self._data[key] = value
        logger.debug(f"WorkingMemory set: {key}")

    def delete(self, key: str) -> None:
        """Supprime une valeur."""
        self._data.pop(key, None)

    def search(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Recherche simple dans la mémoire."""
        results = []
        query_lower = query.lower()

        for key, value in self._data.items():
            if query_lower in str(key).lower() or query_lower in str(value).lower():
                results.append({"key": key, "value": value})
                if len(results) >= limit:
                    break

        return results

    def add_history(self, entry: str) -> None:
        """Ajoute une entrée à l'historique."""
        self._history.append(entry)

    def get_history(self, limit: int = 50) -> List[str]:
        """Retourne l'historique récent."""
        return self._history[-limit:]

    def clear(self) -> None:
        """Efface toute la mémoire."""
        self._data.clear()
        self._history.clear()
        logger.info("WorkingMemory effacée")
