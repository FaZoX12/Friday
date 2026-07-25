"""Tool Registry - Registre dynamique des outils."""

import logging
from typing import Any, Dict, List, Optional

from ..agent.interfaces import ExecutionResult, RiskLevel, Tool

logger = logging.getLogger(__name__)


class ToolRegistry:
    """Registre central des outils disponibles.

    Responsabilité unique : gérer les outils.
    Chaque outil possède une responsabilité unique.
    """

    def __init__(self, llm_provider: Optional[Any] = None) -> None:
        self._tools: Dict[str, Tool] = {}
        self._risk_levels: Dict[str, RiskLevel] = {}
        # ========== CORRECTION: get_llm_provider() renvoyait toujours None ==========
        self._llm_provider: Optional[Any] = llm_provider

    def register(self, tool: Tool) -> None:
        """Enregistre un outil dans le registre.

        Args:
            tool: Instance d'un outil implémentant le protocol Tool.
        """
        self._tools[tool.name] = tool
        self._risk_levels[tool.name] = tool.risk_level
        logger.info(f"Outil enregistré: {tool.name} ({tool.risk_level.value})")

    def get_tool(self, name: str) -> Tool:
        """Récupère un outil par son nom.

        Args:
            name: Nom de l'outil.

        Returns:
            L'outil demandé.

        Raises:
            KeyError: Si l'outil n'existe pas.
        """
        if name not in self._tools:
            raise KeyError(f"Outil inconnu: {name}")
        return self._tools[name]

    def has_tool(self, name: str) -> bool:
        """Vérifie si un outil existe."""
        return name in self._tools

    def get_risk_level(self, name: str) -> RiskLevel:
        """Retourne le niveau de risque d'un outil."""
        return self._risk_levels.get(name, RiskLevel.LOW)

    def list_tools(self) -> List[Dict[str, Any]]:
        """Liste tous les outils disponibles."""
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "risk_level": tool.risk_level.value,
            }
            for tool in self._tools.values()
        ]

    def set_llm_provider(self, llm_provider: Any) -> None:
        """Enregistre le provider LLM à utiliser par le planner et les outils."""
        self._llm_provider = llm_provider
        logger.info("LLM provider enregistré dans ToolRegistry")

    def get_llm_provider(self) -> Optional[Any]:
        """Retourne le provider LLM si disponible."""
        return self._llm_provider
