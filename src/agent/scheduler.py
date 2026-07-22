"""Scheduler - Choisit la prochaine tâche à exécuter."""

import logging
from typing import List, Optional

from .interfaces import Plan, Task, TaskState

logger = logging.getLogger(__name__)


class Scheduler:
    """Choisit la prochaine tâche à exécuter.

    Responsabilité unique : décider quelle Task peut être exécutée.
    Ne prend jamais de décision métier.
    """

    def __init__(self) -> None:
        pass

    def select_next_task(self, plan: Plan) -> Optional[Task]:
        """Sélectionne la prochaine tâche à exécuter.

        Vérifie:
        - Dépendances satisfaites
        - Préconditions
        - État READY
        - Priorité

        Args:
            plan: Le plan d'exécution.

        Returns:
            La prochaine tâche à exécuter, ou None.
        """
        ready_tasks = [t for t in plan.tasks if t.state == TaskState.READY]

        if not ready_tasks:
            # Vérifier si des tâches PENDING peuvent devenir READY
            self._update_ready_tasks(plan)
            ready_tasks = [t for t in plan.tasks if t.state == TaskState.READY]

        if not ready_tasks:
            return None

        # Trier par priorité (plus haute priorité d'abord)
        ready_tasks.sort(key=lambda t: t.priority, reverse=True)

        selected = ready_tasks[0]
        logger.info(f"Tâche sélectionnée: {selected.id} - {selected.description}")
        return selected

    def _update_ready_tasks(self, plan: Plan) -> None:
        """Met à jour les tâches PENDING en READY si leurs dépendances sont satisfaites."""
        task_map = {t.id: t for t in plan.tasks}

        for task in plan.tasks:
            if task.state != TaskState.PENDING:
                continue

            # Vérifier les dépendances
            deps_satisfied = all(
                task_map.get(dep_id, Task(id="", description="")).state == TaskState.SUCCESS
                for dep_id in task.dependencies
            )

            if deps_satisfied:
                task.state = TaskState.READY
                logger.debug(f"Tâche {task.id} passée en READY")

    def mark_task_running(self, task: Task) -> None:
        """Marque une tâche comme en cours d'exécution."""
        task.state = TaskState.RUNNING
        logger.info(f"Tâche {task.id} en cours d'exécution")

    def mark_task_completed(self, task: Task, success: bool) -> None:
        """Marque une tâche comme terminée."""
        task.state = TaskState.SUCCESS if success else TaskState.FAILED
        logger.info(f"Tâche {task.id} terminée: {'succès' if success else 'échec'}")

    def is_plan_complete(self, plan: Plan) -> bool:
        """Vérifie si toutes les tâches sont terminées."""
        terminal_states = {TaskState.SUCCESS, TaskState.FAILED, TaskState.CANCELLED, TaskState.SKIPPED}
        return all(t.state in terminal_states for t in plan.tasks)

    def has_failed_tasks(self, plan: Plan) -> bool:
        """Vérifie si des tâches ont échoué."""
        return any(t.state == TaskState.FAILED for t in plan.tasks)
