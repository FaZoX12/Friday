"""Tests de la machine à états."""

import pytest
from friday.agent.state_machine import StateMachine
from friday.agent.interfaces import RuntimeState


class TestStateMachine:
    """Tests des transitions d'état."""

    def test_initial_state(self):
        sm = StateMachine()
        assert sm.current_state == RuntimeState.IDLE

    def test_valid_transition(self):
        sm = StateMachine()
        assert sm.transition_to(RuntimeState.UNDERSTANDING) is True
        assert sm.current_state == RuntimeState.UNDERSTANDING

    def test_invalid_transition(self):
        sm = StateMachine()
        # IDLE -> EXECUTING est invalide
        assert sm.transition_to(RuntimeState.EXECUTING) is False
        assert sm.current_state == RuntimeState.IDLE

    def test_history(self):
        sm = StateMachine()
        sm.transition_to(RuntimeState.UNDERSTANDING)
        sm.transition_to(RuntimeState.PLANNING)

        history = sm.get_history()
        assert len(history) == 2
        assert history[0] == (RuntimeState.IDLE, RuntimeState.UNDERSTANDING)

    def test_same_state_is_idempotent(self):
        """Rester dans le même état ne doit jamais être rejeté (transition_to(EXECUTING)
        appelé en tout début de tâche alors qu'on y est déjà, pour la 1ère tâche du plan)."""
        sm = StateMachine()
        sm.transition_to(RuntimeState.UNDERSTANDING)
        sm.transition_to(RuntimeState.PLANNING)
        sm.transition_to(RuntimeState.EXECUTING)

        assert sm.transition_to(RuntimeState.EXECUTING) is True
        assert sm.current_state == RuntimeState.EXECUTING

    def test_full_action_task_cycle(self):
        """Reproduit le cycle complet d'une tâche d'action physique corrigé:
        EXECUTING -> OBSERVING -> ACTING -> VALIDATING -> EXECUTING (tâche suivante)
        -> ... -> COMPLETED -> IDLE.

        Avant la correction, OBSERVING -> EXECUTING (nommage précédent d'ACTING)
        échouait systématiquement car absent de VALID_TRANSITIONS.
        """
        sm = StateMachine()
        sm.transition_to(RuntimeState.UNDERSTANDING)
        sm.transition_to(RuntimeState.PLANNING)
        sm.transition_to(RuntimeState.EXECUTING)

        # Cycle tâche 1
        assert sm.transition_to(RuntimeState.OBSERVING) is True
        assert sm.transition_to(RuntimeState.ACTING) is True
        assert sm.transition_to(RuntimeState.VALIDATING) is True

        # Retour à EXECUTING pour préparer la tâche suivante
        assert sm.transition_to(RuntimeState.EXECUTING) is True

        # Cycle tâche 2
        assert sm.transition_to(RuntimeState.OBSERVING) is True
        assert sm.transition_to(RuntimeState.ACTING) is True
        assert sm.transition_to(RuntimeState.VALIDATING) is True

        # Fin du plan
        assert sm.transition_to(RuntimeState.COMPLETED) is True
        assert sm.transition_to(RuntimeState.IDLE) is True
        assert sm.current_state == RuntimeState.IDLE

    def test_conversation_shortcut(self):
        """Une tâche de conversation ne passe jamais par OBSERVING/ACTING:
        EXECUTING -> COMPLETED directement."""
        sm = StateMachine()
        sm.transition_to(RuntimeState.UNDERSTANDING)
        sm.transition_to(RuntimeState.PLANNING)
        sm.transition_to(RuntimeState.EXECUTING)

        assert sm.transition_to(RuntimeState.COMPLETED) is True
        assert sm.current_state == RuntimeState.COMPLETED
