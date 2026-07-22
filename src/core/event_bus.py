"""EventBus - Communication asynchrone entre modules."""

from __future__ import annotations

import logging
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Callable, Dict, List, Optional, Protocol

logger = logging.getLogger(__name__)


class EventType(Enum):
    """Types d'événements du système."""
    TASK_STARTED = auto()
    TASK_FINISHED = auto()
    TASK_FAILED = auto()
    TASK_CANCELLED = auto()
    GOAL_CREATED = auto()
    GOAL_COMPLETED = auto()
    GOAL_CANCELLED = auto()
    SCREEN_UPDATED = auto()
    TOOL_EXECUTED = auto()
    SECURITY_ALERT = auto()
    VOICE_TRANSCRIPT = auto()
    VOICE_SYNTHESIS = auto()
    STATUS_CHANGED = auto()
    ERROR_OCCURRED = auto()


@dataclass(frozen=True)
class Event:
    """Événement immuable du système."""
    type: EventType
    payload: Dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=lambda: __import__('time').time())
    source: str = "unknown"


class EventHandler(Protocol):
    """Protocol pour les gestionnaires d'événements."""
    def __call__(self, event: Event) -> None: ...


class EventBus:
    """Bus d'événements thread-safe pour la communication inter-modules.

    Responsabilité unique : transmettre des événements entre composants
    sans créer de dépendances directes.
    """

    def __init__(self) -> None:
        self._handlers: Dict[EventType, List[EventHandler]] = defaultdict(list)
        self._lock = threading.RLock()
        self._history: List[Event] = []
        self._max_history = 1000

    def subscribe(self, event_type: EventType, handler: EventHandler) -> None:
        """Abonne un handler à un type d'événement."""
        with self._lock:
            if handler not in self._handlers[event_type]:
                self._handlers[event_type].append(handler)
                logger.debug(f"Handler abonné à {event_type.name}")

    def unsubscribe(self, event_type: EventType, handler: EventHandler) -> None:
        """Désabonne un handler."""
        with self._lock:
            handlers = self._handlers[event_type]
            if handler in handlers:
                handlers.remove(handler)

    def publish(self, event: Event) -> None:
        """Publie un événement à tous les abonnés."""
        with self._lock:
            self._history.append(event)
            if len(self._history) > self._max_history:
                self._history.pop(0)
            handlers = list(self._handlers[event.type])

        logger.debug(f"Event publié: {event.type.name} depuis {event.source}")

        for handler in handlers:
            try:
                handler(event)
            except Exception as e:
                logger.error(f"Erreur handler {event.type.name}: {e}")

    def get_history(self, event_type: Optional[EventType] = None, 
                    limit: int = 100) -> List[Event]:
        """Récupère l'historique des événements."""
        with self._lock:
            events = list(self._history)

        if event_type:
            events = [e for e in events if e.type == event_type]

        return events[-limit:]
