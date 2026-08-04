"""Execution Engine — Chef d'orchestre de l'exécution.

Responsabilité unique: exécuter UNE étape à la fois.
Cycle: Observer → Décider → Agir → Observer → Valider → Continuer

EXCEPTION: Les tâches de type 'conversation' court-circuitent ce cycle.

CORRECTION v2.4 — race condition ACTING -> VALIDATING:
Auparavant, la validation capturait l'écran UNE SEULE FOIS, immédiatement
après l'exécution de l'outil. Pour une action asynchrone par nature (lancer
un programme: `os.startfile` rend la main avant même que la fenêtre existe),
cette capture unique arrivait systématiquement trop tôt -> échec quasi
garanti ("échec: None") alors que l'application finissait par s'ouvrir une
seconde ou deux plus tard.

Le correctif remplace la validation "one-shot" par un POLLING borné dans le
temps (`_wait_and_validate`): on retente la capture + validation toutes les
`poll_interval` secondes jusqu'à ce qu'elle passe, ou jusqu'à
`task.validation_timeout_seconds`. C'est la même logique qu'un
`WebDriverWait`/attente explicite dans Selenium/Playwright — on n'attend
JAMAIS plus que nécessaire (sort dès que ça passe), et on laisse le temps
qu'il faut aux actions lentes (le planner peut fixer un
validation_timeout_seconds plus long pour "lancer une application").

Optimisation associée: les tâches `browser` ne nécessitent AUCUNE capture
d'écran (OCR) — leur validation interroge directement le DOM via
BrowserTool.get_page_info(), qui est quasi instantané. Les captures d'écran
inutiles sont donc sautées pour ces tâches (performance + n'a plus besoin
de Tesseract du tout pour le flux navigateur).
"""

import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from .interfaces import (
    ExecutionContext, ExecutionResult, Goal, Plan, RuntimeState,
    ScreenState, Task, TaskState,
)
from .planner import TaskPlanner
from .state_machine import StateMachine
from .scheduler import Scheduler

logger = logging.getLogger(__name__)

MAX_POST_DELAY_SECONDS = 10.0
MAX_VALIDATION_TIMEOUT_SECONDS = 20.0  # garde-fou contre une valeur hallucinée par le LLM
VALIDATION_POLL_INTERVAL_SECONDS = 0.35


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
        llm_provider: Optional[Any] = None,
        prompt_loader: Optional[Any] = None,
    ) -> None:
        self._state_machine = state_machine
        self._scheduler = scheduler
        self._vision = vision_provider
        self._tools = tool_registry
        self._security = security_manager
        self._validator = validator
        self._context: Optional[ExecutionContext] = None

        resolved_llm = llm_provider or self._tools.get_llm_provider()
        self._planner = TaskPlanner(
            llm_provider=resolved_llm,
            prompt_loader=prompt_loader,
            valid_tool_names=self._known_tool_names(),
        )

    def _known_tool_names(self) -> List[str]:
        try:
            names = [t["name"] for t in self._tools.list_tools()]
            return [n for n in names if n != "conversation"] or [
                "mouse", "keyboard", "browser", "internet", "system"
            ]
        except Exception:
            return ["mouse", "keyboard", "browser", "internet", "system"]

    def execute_goal(self, goal: Goal) -> ExecutionResult:
        """Exécute un objectif complet."""
        logger.info(f"Début exécution goal: {goal.description}")

        self._context = ExecutionContext(goal=goal)
        self._state_machine.transition_to(RuntimeState.UNDERSTANDING)

        plan = self._planner.create_plan(goal)
        self._context.plan = plan

        self._state_machine.transition_to(RuntimeState.PLANNING)
        self._state_machine.transition_to(RuntimeState.EXECUTING)

        conversation_result: Optional[ExecutionResult] = None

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
            if result.code == "CONVERSATION_REPLY":
                conversation_result = result

            if not result.success:
                if result.code in ("API_ERROR", "LLM_ERROR", "CONVERSATION_ERROR"):
                    logger.error(f"Erreur API détectée, arrêt: {result.error}")
                    self._state_machine.transition_to(RuntimeState.FAILED)
                    return result

                # ========== CORRECTION: Ne pas retenter une application absente ==========
                if result.code == "APP_NOT_FOUND":
                    logger.warning(f"Tâche {task.id} impossible (Application absente). Aucune récupération possible, on ignore la tâche.")
                    self._scheduler.mark_task_completed(task, False)
                    self._scheduler.cascade_failures(plan, task)
                    continue

                if task.can_retry():
                    logger.info(f"Tentative de récupération pour la tâche {task.id} (Essai {task.retry_count + 1}/{task.max_retries})")
                    self._state_machine.transition_to(RuntimeState.RECOVERING)
                    plan = self._planner.replan(plan, task, result.error or "Erreur inconnue")
                    self._context.plan = plan
                    self._state_machine.transition_to(RuntimeState.EXECUTING)
                    continue
                else:
                    logger.error(f"Tâche {task.id} échouée définitivement: {result.error}")
                    self._scheduler.cascade_failures(plan, task)
                    continue

        success = not self._scheduler.has_failed_tasks(plan)
        final_state = RuntimeState.COMPLETED if success else RuntimeState.FAILED

        if not self._state_machine.transition_to(final_state):
            logger.warning(f"Transition vers {final_state.name} échouée, force reset")
            self._state_machine.force_reset()

        # Priorité absolue à la réponse vocale s'il y en a eu une dans le cycle
        if conversation_result:
            logger.info("🗣️ Goal contient une réponse conversationnelle — propagation du texte LLM")
            return conversation_result

        # ========== CORRECTION: Rattrapage vocal en cas d'échec total du plan ==========
        if not success and self._tools.has_tool("conversation"):
            logger.info("🗣️ Le plan a échoué. Déclenchement du fallback vocal de sécurité.")
            tool = self._tools.get_tool("conversation")
            
            # Lister les raisons d'échec
            failed_reasons = []
            for res in self._context.tool_results:
                if not res.success:
                    msg = getattr(res, "error", res.code)
                    failed_reasons.append(str(msg))
            
            reasons_str = ", ".join(failed_reasons) if failed_reasons else "Raison inconnue"
            auto_res = tool.execute({
                "text": "Ton plan a échoué. Annonce-le vocalement à l'utilisateur de manière concise.",
                "context": f"L'exécution a été interrompue à cause d'erreurs : {reasons_str}",
                "skip_local_search": True
            })
            if auto_res.success:
                return auto_res

        # Auto-génération d'une réponse vocale si des infos ont été récoltées mais oubliées par le planificateur
        gathered_info = []
        for res in self._context.tool_results:
            if res.output and isinstance(res.output, dict):
                for key, val in res.output.items():
                    if key in ("result", "vision_analysis", "analysis", "search_results", "text", "content", "summary", "answer", "title", "url", "query"):
                        gathered_info.append(f"[{res.code}] {key}: {val}")
        
        if gathered_info and self._tools.has_tool("conversation"):
            logger.info("🗣️ Résultats collectés mais aucune conversation planifiée : Synthèse automatique.")
            auto_context = "=== RÉSULTATS DES ACTIONS ===\n" + "\n".join(gathered_info)
            tool = self._tools.get_tool("conversation")
            auto_res = tool.execute({
                "text": "Tu viens d'exécuter une action ou une recherche web. Voici les résultats de ce que tu as trouvé. Fais-en un résumé vocal direct et concis pour Monsieur, avec ta personnalité de Friday. Ne dis pas 'voici les résultats', réponds directement avec l'information.",
                "context": auto_context,
                "skip_local_search": True
            })
            if auto_res.success:
                return auto_res

        output: Dict[str, Any] = {"goal_id": goal.id, "tasks_count": len(plan.tasks)}
        # Consolidation de tous les outputs pour ne rien perdre (ex: analyse visuelle suivie d'un kill_process)
        for res in self._context.tool_results:
            if res.success and res.output:
                if isinstance(res.output, dict):
                    for k, v in res.output.items():
                        if k not in output or k in ("result", "vision_analysis", "analysis", "search_results", "text", "content", "summary", "answer"):
                            output[k] = v
                else:
                    output["result"] = str(res.output)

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
        """Exécute une tâche conversationnelle. Ne touche jamais la state machine."""
        logger.info("🗣️ Mode conversation — exécution directe")

        try:
            if self._tools.has_tool("conversation"):
                # ======== INJECTION DU CONTEXTE D'EXÉCUTION ========
                # On récupère tous les outputs pertinents des tâches précédentes
                # (vision, web search, etc.) pour enrichir le contexte dynamiquement.
                gathered_info = []
                for res in self._context.tool_results:
                    if res.output and isinstance(res.output, dict):
                        for key, val in res.output.items():
                            if key in ("result", "vision_analysis", "analysis", "search_results", "text", "content", "summary", "answer"):
                                gathered_info.append(f"[{res.code}] {val}")
                    elif res.output and isinstance(res.output, str):
                        gathered_info.append(f"[{res.code}] {res.output}")

                if gathered_info:
                    existing_context = task.tool_params.get("context", "")
                    injected_context = existing_context + "\n\n=== RÉSULTATS DES ACTIONS PRÉCÉDENTES ===\n" + "\n".join(gathered_info)
                    task.tool_params["context"] = injected_context
                    logger.info(f"Injecté {len(gathered_info)} résultat(s) dans le contexte conversationnel.")
                # ===================================================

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
            result = ExecutionResult.failure_result("CONVERSATION_ERROR", task.id, str(e))
            result.duration = time.time() - start_time
            self._context.add_tool_result(result)
            self._scheduler.mark_task_completed(task, False)
            return result

    def _requires_visual_validation(self, task: Task) -> bool:
        """False pour les tâches dont la validation ne dépend pas de l'écran
        (navigateur: validé via le DOM). Évite des captures OCR inutiles."""
        return task.tool_name != "browser"

    def _wait_and_validate(self, task: Task) -> Tuple[bool, Optional[ScreenState]]:
        """Retente la validation par polling jusqu'à succès ou timeout.

        Corrige la race condition: une action comme 'lancer Chrome' peut
        rendre la main avant que son effet ne soit visible à l'écran. On
        laisse jusqu'à `task.validation_timeout_seconds` pour que l'effet
        se stabilise, au lieu d'un unique instantané prématuré.
        """
        timeout = min(max(task.validation_timeout_seconds, 0.0), MAX_VALIDATION_TIMEOUT_SECONDS)
        before_state = self._context.screen_state
        needs_screen = self._requires_visual_validation(task)

        deadline = time.time() + timeout
        attempt = 0
        last_screen: Optional[ScreenState] = before_state

        while True:
            attempt += 1
            if needs_screen:
                last_screen = self._vision.capture_screen()

            if self._validator.validate(task, before_state, last_screen):
                if attempt > 1:
                    logger.info(
                        f"✅ Validation réussie après {attempt} tentative(s) "
                        f"({task.description})"
                    )
                return True, last_screen

            if time.time() >= deadline:
                logger.warning(
                    f"⏱️ Validation échouée après {attempt} tentative(s) / "
                    f"{timeout:.1f}s ({task.description})"
                )
                return False, last_screen

            time.sleep(VALIDATION_POLL_INTERVAL_SECONDS)

    def _execute_action_task(self, task: Task, start_time: float) -> ExecutionResult:
        """Exécute une tâche d'action physique avec le cycle complet."""
        if self._state_machine.current_state != RuntimeState.EXECUTING:
            self._state_machine.transition_to(RuntimeState.EXECUTING)

        self._state_machine.transition_to(RuntimeState.OBSERVING)

        # ========== Capture "avant" sautée pour les tâches navigateur (DOM, pas d'écran) ==========
        if self._requires_visual_validation(task):
            screen = self._vision.capture_screen()
            self._context.update_screen(screen)

        if task.tool_name:
            risk = self._tools.get_risk_level(task.tool_name)
            if not self._security.authorize(task, risk):
                logger.warning(f"Action {task.tool_name} refusée par sécurité")
                task.state = TaskState.FAILED
                self._state_machine.transition_to(RuntimeState.FAILED)
                return ExecutionResult.failure_result(
                    "SECURITY_DENIED", task.id, "Action refusée par le Security Manager"
                )

        self._state_machine.transition_to(RuntimeState.ACTING)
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
            result = ExecutionResult.failure_result("EXECUTION_ERROR", task.id, str(e))

        self._state_machine.transition_to(RuntimeState.VALIDATING)

        if result.success:
            # ========== CORRECTION v2.4: attente de stabilisation par polling ==========
            validation_passed, new_screen = self._wait_and_validate(task)
            if new_screen is not None:
                self._context.update_screen(new_screen)
            result.validation_passed = validation_passed

            if not validation_passed:
                result.success = False
                result.code = "VALIDATION_FAILED"
                # ========== CORRECTION: message d'erreur explicite (au lieu de None) ==========
                result.error = (
                    f"L'effet attendu de l'action n'a pas été confirmé après "
                    f"{task.validation_timeout_seconds:.1f}s ({task.description})"
                )

        result.duration = time.time() - start_time
        self._context.add_tool_result(result)
        self._scheduler.mark_task_completed(task, result.success)

        if result.success and task.post_delay_seconds > 0:
            delay = min(task.post_delay_seconds, MAX_POST_DELAY_SECONDS)
            logger.info(f"⏳ Attente post-action: {delay:.1f}s ({task.description})")
            time.sleep(delay)

        return result

    def interrupt(self) -> None:
        """Interrompt l'exécution en cours."""
        self._state_machine.transition_to(RuntimeState.INTERRUPTED)

    def get_context(self) -> Optional[ExecutionContext]:
        """Retourne le contexte d'exécution actuel."""
        return self._context
