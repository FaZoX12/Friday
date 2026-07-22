"""Execution Engine — Chef d'orchestre de l'exécution.

Responsabilité unique: exécuter UNE étape à la fois.
Cycle: Observer → Décider → Agir → Observer → Valider → Continuer

EXCEPTION: Les tâches de type 'conversation' court-circuitent ce cycle.
"""

import logging
import time
from typing import Any, Dict, List, Optional

from .interfaces import (
    ExecutionContext, ExecutionResult, Goal, Plan, RuntimeState,
    ScreenState, Task, TaskState,
)
from .state_machine import StateMachine
from .scheduler import Scheduler

logger = logging.getLogger(__name__)


class ExecutionEngine:
    """Chef d'orchestre de l'exécution des tâches."""

    def __init__(
        self,
        state_machine: StateMachine,
        scheduler: Scheduler,
        vision_provider: Any,
        tool_registry: Any,
        security_manager: Any,
        validator: Any,
    ) -> None:
        self._state_machine = state_machine
        self._scheduler = scheduler
        self._vision = vision_provider
        self._tools = tool_registry
        self._security = security_manager
        self._validator = validator
        self._context: Optional[ExecutionContext] = None

    def execute_goal(self, goal: Goal) -> ExecutionResult:
        """Exécute un objectif complet."""
        logger.info(f"Début exécution goal: {goal.description}")

        self._context = ExecutionContext(goal=goal)
        self._state_machine.transition_to(RuntimeState.UNDERSTANDING)

        from .planner import TaskPlanner
        planner = TaskPlanner(self._tools.get_llm_provider())
        plan = planner.create_plan(goal)
        self._context.plan = plan

        self._state_machine.transition_to(RuntimeState.PLANNING)
        self._state_machine.transition_to(RuntimeState.EXECUTING)

        # ========== GARDER LA TRACE DU DERNIER RÉSULTAT ==========
        last_task_result: Optional[ExecutionResult] = None

        while not self._scheduler.is_plan_complete(plan):
            if self._state_machine.current_state == RuntimeState.INTERRUPTED:
                logger.warning("Exécution interrompue")
                return ExecutionResult.failure_result(
                    "INTERRUPTED", "", "Exécution interrompue par l'utilisateur"
                )

            task = self._scheduler.select_next_task(plan)
            if task is None:
                break

            result = self._execute_single_task(task)
            last_task_result = result

            # ========== PROPAGATION ERREUR API ==========
            if not result.success:
                if result.code in ("API_ERROR", "LLM_ERROR", "CONVERSATION_ERROR"):
                    logger.error(f"Erreur API détectée, arrêt: {result.error}")
                    self._state_machine.transition_to(RuntimeState.FAILED)
                    return result  # Propager l'erreur à la GUI

                if not task.can_retry():
                    logger.error(f"Tâche {task.id} échouée définitivement")
                    break

        success = not self._scheduler.has_failed_tasks(plan)
        final_state = RuntimeState.COMPLETED if success else RuntimeState.FAILED

        # Transition propre (maintenant autorisée: EXECUTING → COMPLETED/IDLE)
        if not self._state_machine.transition_to(final_state):
            logger.warning(f"Transition vers {final_state.name} échouée, force reset")
            self._state_machine.force_reset()

        # ========== PROPAGATION DU TEXTE DE RÉPONSE ==========
        # Si la dernière tâche était une conversation, retourner SON résultat
        # pour que le texte LLM remonte jusqu'à la GUI et au TTS.
        if last_task_result and last_task_result.code == "CONVERSATION_REPLY":
            logger.info("🗣️ Goal terminé en mode conversation — propagation du texte LLM")
            return last_task_result

        # Sinon, construire un résultat générique mais enrichi avec le contenu
        # de la dernière tâche (au cas où il y aurait un message utile).
        output: Dict[str, Any] = {"goal_id": goal.id, "tasks_count": len(plan.tasks)}
        if last_task_result and hasattr(last_task_result, "output") and last_task_result.output:
            if isinstance(last_task_result.output, dict):
                output.update(last_task_result.output)
            else:
                output["result"] = str(last_task_result.output)

        return ExecutionResult(
            success=success,
            code="GOAL_COMPLETED" if success else "GOAL_FAILED",
            output=output,
        )

    def _execute_single_task(self, task: Task) -> ExecutionResult:
        """Exécute une seule tâche."""
        logger.info(f"Exécution tâche: {task.description}")
        start_time = time.time()

        self._scheduler.mark_task_running(task)

        if task.tool_name == "conversation":
            return self._execute_conversation_task(task, start_time)

        return self._execute_action_task(task, start_time)

    def _execute_conversation_task(self, task: Task, start_time: float) -> ExecutionResult:
        """Exécute une tâche conversationnelle."""
        logger.info("🗣️ Mode conversation — exécution directe")

        try:
            if self._tools.has_tool("conversation"):
                tool = self._tools.get_tool("conversation")
                result = tool.execute(task.tool_params)
            else:
                result = ExecutionResult.success_result(
                    "CONVERSATION_REPLY",
                    task.id,
                    {"response": f"Friday a reçu: '{task.tool_params.get('text', '')}'"}
                )

            result.duration = time.time() - start_time
            result.validation_passed = True
            self._context.add_tool_result(result)
            self._scheduler.mark_task_completed(task, result.success)

            logger.info(f"💬 Réponse conversation en {result.duration:.2f}s")
            return result

        except Exception as e:
            logger.exception(f"Erreur conversation {task.id}")
            result = ExecutionResult.failure_result(
                "CONVERSATION_ERROR", task.id, str(e)
            )
            result.duration = time.time() - start_time
            self._context.add_tool_result(result)
            self._scheduler.mark_task_completed(task, False)
            return result

    def _execute_action_task(self, task: Task, start_time: float) -> ExecutionResult:
        """Exécute une tâche d'action physique avec le cycle complet."""

        self._state_machine.transition_to(RuntimeState.OBSERVING)
        screen = self._vision.capture_screen()
        self._context.update_screen(screen)

        if task.tool_name:
            risk = self._tools.get_risk_level(task.tool_name)
            if not self._security.authorize(task, risk):
                logger.warning(f"Action {task.tool_name} refusée par sécurité")
                task.state = TaskState.FAILED
                return ExecutionResult.failure_result(
                    "SECURITY_DENIED", task.id, "Action refusée par le Security Manager"
                )

        self._state_machine.transition_to(RuntimeState.EXECUTING)
        try:
            if task.tool_name and self._tools.has_tool(task.tool_name):
                tool = self._tools.get_tool(task.tool_name)
                result = tool.execute(task.tool_params)
            else:
                result = ExecutionResult.success_result(
                    "SIMULATED", task.id, {"message": "Tâche simulée"}
                )
        except Exception as e:
            logger.exception(f"Erreur exécution tâche {task.id}")
            result = ExecutionResult.failure_result(
                "EXECUTION_ERROR", task.id, str(e)
            )

        self._state_machine.transition_to(RuntimeState.VALIDATING)
        if result.success:
            new_screen = self._vision.capture_screen()
            validation_passed = self._validator.validate(
                task, self._context.screen_state, new_screen
            )
            result.validation_passed = validation_passed

            if not validation_passed:
                result.success = False
                result.code = "VALIDATION_FAILED"

        result.duration = time.time() - start_time
        self._context.add_tool_result(result)
        self._scheduler.mark_task_completed(task, result.success)

        return result

    def interrupt(self) -> None:
        """Interrompt l'exécution en cours."""
        self._state_machine.transition_to(RuntimeState.INTERRUPTED)

    def get_context(self) -> Optional[ExecutionContext]:
        """Retourne le contexte d'exécution actuel."""
        return self._context
