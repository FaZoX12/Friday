"""Status Provider - Fournit l'état du système."""

import logging
import threading
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Dict, Optional

from ..agent.interfaces import RuntimeState

logger = logging.getLogger(__name__)


class SystemStatus(Enum):
    """État global du système."""
    IDLE = "idle"
    LISTENING = "listening"
    PROCESSING = "processing"
    EXECUTING = "executing"
    ERROR = "error"


@dataclass
class StatusSnapshot:
    """Snapshot de l'état du système."""
    runtime_state: str = "idle"
    system_status: str = "idle"
    is_listening: bool = False
    current_goal: Optional[str] = None
    current_task: Optional[str] = None
    last_error: Optional[str] = None
    uptime: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)


class StatusProvider:
    """Fournit l'état actuel du système.

    Thread-safe. Utilisé par la GUI et les autres modules.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._runtime_state = RuntimeState.IDLE
        self._system_status = SystemStatus.IDLE
        self._is_listening = False
        self._current_goal: Optional[str] = None
        self._current_task: Optional[str] = None
        self._last_error: Optional[str] = None
        self._start_time = __import__('time').time()
        self._metadata: Dict[str, Any] = {}

    def status(self) -> StatusSnapshot:
        """Retourne l'état actuel."""
        with self._lock:
            return StatusSnapshot(
                runtime_state=self._runtime_state.name.lower(),
                system_status=self._system_status.value,
                is_listening=self._is_listening,
                current_goal=self._current_goal,
                current_task=self._current_task,
                last_error=self._last_error,
                uptime=__import__('time').time() - self._start_time,
                metadata=dict(self._metadata),
            )

    def set_runtime_state(self, state: RuntimeState) -> None:
        """Met à jour l'état du runtime."""
        with self._lock:
            self._runtime_state = state
            logger.debug(f"Runtime state: {state.name}")

    def set_system_status(self, status: SystemStatus) -> None:
        """Met à jour le statut système."""
        with self._lock:
            self._system_status = status
            logger.info(f"System status: {status.value}")

    def set_listening(self, listening: bool) -> None:
        """Met à jour l'état d'écoute."""
        with self._lock:
            self._is_listening = listening
            if listening:
                self._system_status = SystemStatus.LISTENING
            else:
                self._system_status = SystemStatus.IDLE

    def set_current_goal(self, goal: Optional[str]) -> None:
        """Met à jour l'objectif actuel."""
        with self._lock:
            self._current_goal = goal

    def set_current_task(self, task: Optional[str]) -> None:
        """Met à jour la tâche actuelle."""
        with self._lock:
            self._current_task = task

    def set_error(self, error: str) -> None:
        """Enregistre une erreur."""
        with self._lock:
            self._last_error = error
            self._system_status = SystemStatus.ERROR
            logger.error(f"Status error: {error}")

    def set_metadata(self, key: str, value: Any) -> None:
        """Met à jour les métadonnées."""
        with self._lock:
            self._metadata[key] = value
