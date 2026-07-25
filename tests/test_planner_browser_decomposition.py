"""Tests du Planner — non-régression du bug 'raccourci Google'."""

import pytest
from friday.agent.planner import TaskPlanner
from friday.agent.interfaces import Goal


class TestPlannerBrowserDecomposition:
    """Vérifie que le planner ne construit plus d'URL Google pour un site nommé."""

    def test_heuristic_fallback_uses_search_in_page_for_named_site(self):
        """'cherche X sur YouTube' doit devenir open_url(youtube) + search_in_page(X),
        jamais une recherche Google générique sur la phrase entière."""
        planner = TaskPlanner(llm_provider=None)  # force le mode dégradé
        goal = Goal(id="g1", description="ouvre chrome et cherche Squeezie sur YouTube")
        plan = planner.create_plan(goal)

        assert len(plan.tasks) == 2

        open_task, search_task = plan.tasks[0], plan.tasks[1]
        assert open_task.tool_name == "browser"
        assert open_task.tool_params["action"] == "open_url"
        assert "youtube.com" in open_task.tool_params["url"]

        assert search_task.tool_name == "browser"
        assert search_task.tool_params["action"] == "search_in_page"
        assert search_task.tool_params["query"].lower() == "squeezie"
        assert search_task.dependencies == [open_task.id]

        # Non-régression explicite: pas de google.com/search dans le plan
        for task in plan.tasks:
            url = task.tool_params.get("url", "")
            assert "google.com/search" not in url

    def test_llm_plan_filters_hallucinated_tool_and_resolves_dependencies(self):
        """Le planner doit filtrer un outil halluciné par le LLM et résoudre
        correctement les dépendances vers les nouveaux ids générés."""

        class FakeLLM:
            def generate_structured(self, prompt, schema, **kwargs):
                return {
                    "tasks": [
                        {"id": "t1", "description": "Ouvrir YouTube", "tool_name": "browser",
                         "tool_params": {"action": "open_url", "url": "https://www.youtube.com"},
                         "dependencies": [], "priority": 0, "post_delay_seconds": 1.5},
                        {"id": "t2", "description": "Chercher Squeezie", "tool_name": "browser",
                         "tool_params": {"action": "search_in_page", "query": "Squeezie"},
                         "dependencies": ["t1"], "priority": 0, "post_delay_seconds": 1.0},
                        {"id": "t3", "description": "Outil invalide", "tool_name": "photoshop",
                         "tool_params": {}, "dependencies": ["t2"], "priority": 0,
                         "post_delay_seconds": 0},
                    ],
                    "reasoning": "test",
                }

        planner = TaskPlanner(
            llm_provider=FakeLLM(),
            valid_tool_names=["mouse", "keyboard", "browser", "internet", "system"],
        )
        goal = Goal(id="g2", description="ouvre chrome et cherche Squeezie sur YouTube")
        plan = planner.create_plan(goal)

        assert len(plan.tasks) == 2  # l'outil "photoshop" doit être filtré
        assert plan.tasks[1].dependencies == [plan.tasks[0].id]
