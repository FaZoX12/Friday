"""Conversation Manager - Gère les interactions utilisateur.

Responsabilité unique: recevoir les demandes et coordonner.
Ne prend aucune décision d'automatisation.
"""

import logging
import uuid
from typing import Any, Dict, List, Optional

from .interfaces import ExecutionResult, Goal, RuntimeState
from .goal_manager import GoalManager
from .execution_engine import ExecutionEngine
from .state_machine import StateMachine

logger = logging.getLogger(__name__)


class ConversationManager:
    """Gère les conversations et soumet les demandes au système."""

    def __init__(
        self,
        goal_manager: GoalManager,
        execution_engine: ExecutionEngine,
    ) -> None:
        self._goal_manager = goal_manager
        self._execution_engine = execution_engine
        self._history: List[Dict[str, Any]] = []
        self._current_session_id: Optional[str] = None

    def submit(self, user_input: str) -> ExecutionResult:
        """Soumet une demande utilisateur au système.

        Réinitialise la machine à états si elle est bloquée (FAILED, COMPLETED, etc.)
        pour permettre le traitement d'une nouvelle requête.

        Args:
            user_input: Demande naturelle de l'utilisateur.

        Returns:
            Résultat de l'exécution.
        """
        logger.info(f"Nouvelle demande: {user_input}")

        # ========== CORRECTION: Réinitialiser l'état si bloqué ==========
        state_machine = self._execution_engine._state_machine
        current = state_machine.current_state

        if current in (RuntimeState.FAILED, RuntimeState.COMPLETED, RuntimeState.INTERRUPTED):
            logger.info(f"🔄 État bloqué ({current.name}), réinitialisation vers IDLE")
            state_machine.force_reset()
        elif current != RuntimeState.IDLE:
            # Tenter une transition normale vers IDLE
            if not state_machine.transition_to(RuntimeState.IDLE):
                logger.warning(f"Impossible de revenir à IDLE depuis {current.name}, force reset")
                state_machine.force_reset()

        # Créer une session
        self._current_session_id = str(uuid.uuid4())[:8]

        # Extraire l'historique récent (les 3 derniers échanges)
        recent_history = self.get_history(limit=3)
        history_context = []
        for h in recent_history:
            history_context.append(f"User: {h['input']}")
            if h['result'] and h['result'].output and isinstance(h['result'].output, dict):
                resp = h['result'].output.get('response')
                if resp:
                    history_context.append(f"Friday: {resp}")
        history_str = "\n".join(history_context) if history_context else "Aucun historique."

        # Créer le goal en lui passant l'historique dans les métadonnées
        goal = self._goal_manager.create_goal(
            user_input, 
            metadata={"history": history_str}
        )

        # Exécuter
        result = self._execution_engine.execute_goal(goal)

        # Historiser
        self._history.append({
            "session_id": self._current_session_id,
            "input": user_input,
            "goal_id": goal.id,
            "result": result,
        })

        return result

    def get_history(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Retourne l'historique des conversations."""
        return self._history[-limit:]

    def clear_history(self) -> None:
        """Efface l'historique."""
        self._history.clear()
        logger.info("Historique effacé")

    def get_last_response(self) -> Optional[str]:
        """Retourne la dernière réponse texte de Friday.

        Utile pour la synthèse vocale après une conversation.
        """
        if not self._history:
            return None

        last = self._history[-1]
        result = last.get("result")
        if result and result.output:
            return result.output.get("response")
        return None
