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
