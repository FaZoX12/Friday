"""Base Tool - Classe de base pour tous les outils."""

import logging
from abc import ABC, abstractmethod
from typing import Any, Dict

from ..agent.interfaces import ExecutionResult, RiskLevel, Tool

logger = logging.getLogger(__name__)


class BaseTool(ABC, Tool):
    """Classe de base abstraite pour tous les outils.

    Responsabilité unique : exécuter une action.
    Ne réfléchit jamais. Ne prend aucune décision.
    """

    name: str = ""
    description: str = ""
    risk_level: RiskLevel = RiskLevel.LOW

    def execute(self, params: Dict[str, Any]) -> ExecutionResult:
        """Exécute l'outil avec les paramètres donnés.

        Args:
            params: Paramètres de l'action.

        Returns:
            Résultat structuré de l'exécution.
        """
        logger.info(f"Exécution outil: {self.name} avec {params}")

        # Validation des paramètres
        if not self.validate_params(params):
            return ExecutionResult.failure_result(
                "INVALID_PARAMS", "", "Paramètres invalides"
            )

        try:
            return self._execute_impl(params)
        except Exception as e:
            logger.exception(f"Erreur outil {self.name}")
            return ExecutionResult.failure_result(
                "TOOL_ERROR", "", str(e)
            )

    @abstractmethod
    def _execute_impl(self, params: Dict[str, Any]) -> ExecutionResult:
        """Implémentation spécifique de l'outil.

        À surcharger dans chaque outil concret.
        """
        ...

    @abstractmethod
    def validate_params(self, params: Dict[str, Any]) -> bool:
        """Valide les paramètres avant exécution.

        À surcharger dans chaque outil concret.
        """
        ...
