"""Dependency Injection Container."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Type, TypeVar

T = TypeVar("T")


@dataclass
class Container:
    """Container d'injection de dépendances simple.

    Responsabilité unique : résoudre et stocker les dépendances.
    """
    _registry: Dict[str, Any] = field(default_factory=dict)

    def register(self, interface: Type[T], implementation: T) -> None:
        """Enregistre une implémentation pour une interface."""
        self._registry[interface.__name__] = implementation

    def resolve(self, interface: Type[T]) -> T:
        """Résout une dépendance par son interface."""
        name = interface.__name__
        if name not in self._registry:
            raise KeyError(f"Dépendance non enregistrée: {name}")
        return self._registry[name]

    def has(self, interface: Type[T]) -> bool:
        """Vérifie si une dépendance est enregistrée."""
        return interface.__name__ in self._registry
