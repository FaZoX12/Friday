"""State Machine - Gère les états du runtime.

CORRECTION v2.1: séparation macro/micro (voir interfaces.py::RuntimeState).
Le cycle Observer -> Agir -> Valider d'une tâche physique utilise désormais
OBSERVING -> ACTING -> VALIDATING, complètement dissocié de l'état EXECUTING
qui représente uniquement "la boucle du plan tourne".
"""

import logging
from typing import Callable, Dict, List, Optional

from .interfaces import RuntimeState

logger = logging.getLogger(__name__)


class StateMachine:
    """Machine à états du Runtime.

    Responsabilité unique : gérer les transitions d'état valides.
    """

    # Transitions valides
    VALID_TRANSITIONS: Dict[RuntimeState, List[RuntimeState]] = {
        RuntimeState.IDLE: [
            RuntimeState.UNDERSTANDING, RuntimeState.INTERRUPTED
        ],
        RuntimeState.UNDERSTANDING: [
            RuntimeState.PLANNING, RuntimeState.FAILED, RuntimeState.INTERRUPTED
        ],
        RuntimeState.PLANNING: [
            RuntimeState.EXECUTING, RuntimeState.FAILED, RuntimeState.INTERRUPTED
        ],
        RuntimeState.EXECUTING: [
            # Début d'un cycle de tâche physique (Observer d'abord)
            RuntimeState.OBSERVING,
            # Fin directe (tâche de conversation, aucune action physique)
            RuntimeState.COMPLETED,
            # Reset propre demandé par le ConversationManager
            RuntimeState.IDLE,
            RuntimeState.FAILED,
            RuntimeState.INTERRUPTED,
        ],
        RuntimeState.OBSERVING: [
            # L'outil physique va maintenant s'exécuter réellement
            RuntimeState.ACTING,
            RuntimeState.FAILED,
            RuntimeState.INTERRUPTED,
        ],
        RuntimeState.ACTING: [
            RuntimeState.VALIDATING,
            RuntimeState.FAILED,
            RuntimeState.INTERRUPTED,
        ],
        RuntimeState.VALIDATING: [
            # Retour à EXECUTING = la boucle macro reprend pour la tâche suivante
            RuntimeState.EXECUTING,
            RuntimeState.COMPLETED,
            RuntimeState.RECOVERING,
            RuntimeState.FAILED,
            RuntimeState.INTERRUPTED,
        ],
        RuntimeState.RECOVERING: [
            RuntimeState.EXECUTING, RuntimeState.FAILED, RuntimeState.INTERRUPTED
        ],
        RuntimeState.COMPLETED: [RuntimeState.IDLE],
        RuntimeState.FAILED: [
            RuntimeState.IDLE,
            RuntimeState.UNDERSTANDING,
            RuntimeState.INTERRUPTED,
        ],
        RuntimeState.WAITING: [
            RuntimeState.EXECUTING, RuntimeState.INTERRUPTED
        ],
        RuntimeState.INTERRUPTED: [RuntimeState.IDLE],
    }

    def __init__(self) -> None:
        self._state = RuntimeState.IDLE
        self._transitions_history: List[tuple[RuntimeState, RuntimeState]] = []
        self._handlers: Dict[RuntimeState, List[Callable[[RuntimeState], None]]] = {
            state: [] for state in RuntimeState
        }

    @property
    def current_state(self) -> RuntimeState:
        """État actuel de la machine."""
        return self._state

    def can_transition_to(self, new_state: RuntimeState) -> bool:
        """Vérifie si une transition est valide."""
        return new_state in self.VALID_TRANSITIONS.get(self._state, [])

    def transition_to(self, new_state: RuntimeState) -> bool:
        """Effectue une transition d'état si valide.

        Args:
            new_state: L'état cible.

        Returns:
            True si la transition a réussi, False sinon.
        """
        # Idempotence: rester dans le même état n'est jamais une erreur
        # (utile pour le premier appel EXECUTING au début d'une tâche).
        if new_state == self._state:
            return True

        if not self.can_transition_to(new_state):
            logger.error(
                f"Transition invalide: {self._state.name} -> {new_state.name}"
            )
            return False

        old_state = self._state
        self._state = new_state
        self._transitions_history.append((old_state, new_state))

        logger.info(f"Transition: {old_state.name} -> {new_state.name}")

        # Notifier les handlers
        for handler in self._handlers.get(new_state, []):
            try:
                handler(old_state)
            except Exception as e:
                logger.error(f"Erreur handler état {new_state.name}: {e}")

        return True

    def force_reset(self) -> None:
        """Force la machine à l'état IDLE, quelle que soit l'état actuel.

        Utilisé pour réinitialiser proprement après un échec
        avant de traiter une nouvelle requête.
        """
        old_state = self._state
        self._state = RuntimeState.IDLE
        self._transitions_history.append((old_state, RuntimeState.IDLE))
        logger.info(f"🔄 RESET forcé: {old_state.name} -> IDLE")

    def on_enter(self, state: RuntimeState, handler: Callable[[RuntimeState], None]) -> None:
        """Enregistre un handler pour l'entrée dans un état."""
        self._handlers[state].append(handler)

    def get_history(self) -> List[tuple[RuntimeState, RuntimeState]]:
        """Retourne l'historique des transitions."""
        return list(self._transitions_history)
