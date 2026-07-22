"""Interfaces et types fondamentaux de l'agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Dict, List, Optional, Protocol, runtime_checkable


class TaskState(Enum):
    """États possibles d'une tâche."""
    PENDING = auto()
    READY = auto()
    RUNNING = auto()
    WAITING = auto()
    SUCCESS = auto()
    FAILED = auto()
    CANCELLED = auto()
    SKIPPED = auto()


class RuntimeState(Enum):
    """États du runtime agent."""
    IDLE = auto()
    UNDERSTANDING = auto()
    PLANNING = auto()
    EXECUTING = auto()
    OBSERVING = auto()
    VALIDATING = auto()
    RECOVERING = auto()
    COMPLETED = auto()
    FAILED = auto()
    WAITING = auto()
    INTERRUPTED = auto()


class RiskLevel(Enum):
    """Niveaux de risque des actions."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass(frozen=True)
class Goal:
    """Objectif immuable d'une session.

    Le Goal reste présent durant toute la session et ne disparaît jamais.
    """
    id: str
    description: str
    created_at: float = field(default_factory=lambda: __import__('time').time())
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Task:
    """Tâche atomique du plan d'exécution.

    Une Task = une seule intention.
    """
    id: str
    description: str
    state: TaskState = TaskState.PENDING
    priority: int = 0
    preconditions: List[str] = field(default_factory=list)
    postconditions: List[str] = field(default_factory=list)
    timeout_seconds: float = 30.0
    max_retries: int = 3
    retry_count: int = 0
    dependencies: List[str] = field(default_factory=list)
    tool_name: Optional[str] = None
    tool_params: Dict[str, Any] = field(default_factory=dict)

    def is_ready(self) -> bool:
        """Vérifie si la tâche est prête à être exécutée."""
        return self.state == TaskState.READY

    def can_retry(self) -> bool:
        """Vérifie si la tâche peut être relancée."""
        return self.retry_count < self.max_retries


@dataclass
class Plan:
    """Plan d'exécution composé de tâches ordonnées."""
    goal_id: str
    tasks: List[Task] = field(default_factory=list)
    created_at: float = field(default_factory=lambda: __import__('time').time())

    def get_pending_tasks(self) -> List[Task]:
        """Retourne les tâches en attente."""
        return [t for t in self.tasks if t.state == TaskState.PENDING]

    def get_next_ready_task(self) -> Optional[Task]:
        """Retourne la prochaine tâche prête."""
        for task in self.tasks:
            if task.state == TaskState.READY:
                return task
        return None


@dataclass
class ExecutionResult:
    """Résultat structuré d'une exécution.

    Jamais de texte libre. Toujours structuré.
    """
    success: bool
    code: str
    task_id: Optional[str] = None
    duration: float = 0.0
    retries: int = 0
    validation_passed: bool = False
    output: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None

    @classmethod
    def success_result(
        cls, code: str, task_id: str, output: Dict[str, Any] = None
    ) -> ExecutionResult:
        """Crée un résultat de succès."""
        return cls(
            success=True,
            code=code,
            task_id=task_id,
            output=output or {},
            validation_passed=True,
        )

    @classmethod
    def failure_result(
        cls, code: str, task_id: str, error: str
    ) -> ExecutionResult:
        """Crée un résultat d'échec."""
        return cls(
            success=False,
            code=code,
            task_id=task_id,
            error=error,
            validation_passed=False,
        )


@dataclass
class ScreenState:
    """État structuré de l'écran.

    Le Vision System ne prend jamais de décision.
    Il observe uniquement.
    """
    timestamp: float
    resolution: tuple[int, int] = (1920, 1080)
    active_window: Optional[Dict[str, Any]] = None
    windows: List[Dict[str, Any]] = field(default_factory=list)
    buttons: List[Dict[str, Any]] = field(default_factory=list)
    textboxes: List[Dict[str, Any]] = field(default_factory=list)
    texts: List[Dict[str, Any]] = field(default_factory=list)
    icons: List[Dict[str, Any]] = field(default_factory=list)
    menus: List[Dict[str, Any]] = field(default_factory=list)
    mouse_position: Dict[str, int] = field(default_factory=lambda: {"x": 0, "y": 0})
    raw_image_path: Optional[str] = None

    def find_button(self, text: str) -> Optional[Dict[str, Any]]:
        """Trouve un bouton par son texte."""
        for btn in self.buttons:
            if text.lower() in btn.get("text", "").lower():
                return btn
        return None

    def find_text(self, text: str) -> Optional[Dict[str, Any]]:
        """Trouve un texte à l'écran."""
        for t in self.texts:
            if text.lower() in t.get("content", "").lower():
                return t
        return None


@dataclass
class ExecutionContext:
    """Contexte partagé entre les modules durant l'exécution.

    Contient tout ce dont les modules ont besoin pour communiquer
    sans dépendance directe.
    """
    goal: Optional[Goal] = None
    plan: Optional[Plan] = None
    current_task: Optional[Task] = None
    working_memory: Dict[str, Any] = field(default_factory=dict)
    screen_state: Optional[ScreenState] = None
    tool_results: List[ExecutionResult] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    history: List[str] = field(default_factory=list)
    start_time: float = field(default_factory=lambda: __import__('time').time())

    def add_tool_result(self, result: ExecutionResult) -> None:
        """Ajoute un résultat d'outil au contexte."""
        self.tool_results.append(result)

    def add_error(self, error: str) -> None:
        """Ajoute une erreur au contexte."""
        self.errors.append(error)

    def update_screen(self, screen: ScreenState) -> None:
        """Met à jour l'état de l'écran."""
        self.screen_state = screen


# Protocols pour l'injection de dépendances

@runtime_checkable
class LLMProvider(Protocol):
    """Interface pour les providers LLM."""

    def generate(self, prompt: str, **kwargs: Any) -> str:
        """Génère une réponse texte."""
        ...

    def generate_structured(self, prompt: str, schema: Dict[str, Any], **kwargs: Any) -> Dict[str, Any]:
        """Génère une réponse structurée selon un schéma JSON."""
        ...

    def supports_vision(self) -> bool:
        """Indique si le provider supporte l'analyse d'images."""
        ...


@runtime_checkable
class VisionProvider(Protocol):
    """Interface pour le système de vision."""

    def capture_screen(self) -> ScreenState:
        """Capture l'écran et retourne un ScreenState."""
        ...

    def capture_region(self, x: int, y: int, width: int, height: int) -> ScreenState:
        """Capture une région spécifique."""
        ...


@runtime_checkable
class Tool(Protocol):
    """Interface pour les outils."""

    name: str
    description: str
    risk_level: RiskLevel

    def execute(self, params: Dict[str, Any]) -> ExecutionResult:
        """Exécute l'outil avec les paramètres donnés."""
        ...

    def validate_params(self, params: Dict[str, Any]) -> bool:
        """Valide les paramètres avant exécution."""
        ...


@runtime_checkable
class MemoryRepository(Protocol):
    """Interface pour les repositories de mémoire."""

    def get(self, key: str) -> Optional[Any]:
        """Récupère une valeur."""
        ...

    def set(self, key: str, value: Any) -> None:
        """Définit une valeur."""
        ...

    def delete(self, key: str) -> None:
        """Supprime une valeur."""
        ...

    def search(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Recherche dans la mémoire."""
        ...
