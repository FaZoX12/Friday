"""Tests du Goal Manager."""

import pytest
from friday.agent.goal_manager import GoalManager


class TestGoalManager:
    """Tests de la création et gestion des goals."""

    def test_create_goal(self):
        gm = GoalManager()
        goal = gm.create_goal("Ouvre Discord")

        assert goal.description == "Ouvre Discord"
        assert goal.id is not None
        assert len(goal.id) > 0

    def test_get_current_goal(self):
        gm = GoalManager()
        assert gm.get_current_goal() is None

        goal = gm.create_goal("Test")
        assert gm.get_current_goal() == goal

    def test_clear_goal(self):
        gm = GoalManager()
        gm.create_goal("Test")
        gm.clear_goal()

        assert gm.get_current_goal() is None
