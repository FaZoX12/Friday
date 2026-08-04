"""UI Control Tool - Permet à l'agent de manipuler son interface (HUD).

Envoie des commandes à la boucle principale PySide6 via le StatusProvider.
"""

from typing import Any, Dict
import logging

from ..agent.interfaces import ExecutionResult, RiskLevel
from .base_tool import BaseTool

logger = logging.getLogger(__name__)

class UIControlTool(BaseTool):
    """Contrôle l'interface graphique holographique de Friday."""

    name = "ui_control"
    description = (
        "Permet de modifier l'interface visuelle de Friday (HUD) et de contrôler les widgets à l'écran. "
        "Cet outil contrôle DIRECTEMENT les composants PySide6 internes du HUD holographique.\n\n"
        "--- ACTIONS DISPONIBLES ---\n"
        "- 'show_cpu_widget' : Affiche le widget de température CPU sur le HUD. UTILISE CETTE ACTION pour toute demande comme \"affiche la température du CPU\", \"montre le CPU\", \"stats CPU\". N'ouvre JAMAIS Taskmgr.exe et n'utilise JAMAIS analyze_screen.\n"
        "- 'hide_cpu_widget' : Masque le widget CPU du HUD. UTILISE CETTE ACTION pour \"masque la température\", \"cache le CPU\", \"enlève les stats\". Ne tue JAMAIS de processus (kill_process) pour masquer l'interface.\n"
        "- 'show_gpu_widget' : Affiche le widget GPU sur le HUD.\n"
        "- 'hide_gpu_widget' : Masque le widget GPU du HUD.\n"
        "- 'move_sphere' : Déplace la sphère de particules (position: 'center', 'left', 'right').\n\n"
        "--- EXEMPLES D'ORDRES VOCAUX TRAITÉS ---\n"
        "- \"Affiche la température du CPU\" → action=\"show_cpu_widget\"\n"
        "- \"Masque la température du CPU\" → action=\"hide_cpu_widget\"\n"
        "- \"Montre les stats GPU\" → action=\"show_gpu_widget\"\n"
        "- \"Cache le clavier virtuel\" → action=\"hide_keyboard\" (via system_tool)\n\n"
        "--- INTERDICTION ABSOLUE ---\n"
        "Pour afficher/masquer un widget UI : N'utilise JAMAIS system/launch_program (Taskmgr.exe), system/analyze_screen, ou system/kill_process. Ces widgets sont des composants PySide6 internes."
    )
    risk_level = RiskLevel.LOW

    def __init__(self, status_provider: Any = None) -> None:
        super().__init__()
        self._status = status_provider

    def set_status_provider(self, status_provider: Any) -> None:
        """Injecte le StatusProvider."""
        self._status = status_provider

    def validate_params(self, params: Dict[str, Any]) -> bool:
        if "action" not in params:
            return False
        return True

    def _execute_impl(self, params: Dict[str, Any]) -> ExecutionResult:
        if not self._status:
            return ExecutionResult.failure_result("NO_STATUS_PROVIDER", "", "Le StatusProvider n'est pas configuré.")

        action = params.get("action")
        
        if action == "move_sphere":
            position = params.get("position", "center")
            current_cmds = self._status.status().metadata.get("ui_commands", [])
            new_cmds = list(current_cmds)
            new_cmds.append({
                "action": "move_sphere",
                "position": position
            })
            self._status.set_metadata("ui_commands", new_cmds)
            return ExecutionResult.success_result(
                "UI_MOVED", "", f"L'interface a été déplacée vers la position: {position}"
            )
            
        elif action in ("show_cpu_widget", "show_gpu_widget"):
            show_cpu = (action == "show_cpu_widget")
            show_gpu = (action == "show_gpu_widget")
            # Met à jour les métadonnées UI. Le widget possède son propre QTimer interne pour lire les valeurs matérielles de manière autonome.
            self._status.set_metadata("telemetry_data", {"show_cpu": show_cpu, "show_gpu": show_gpu})
            return ExecutionResult.success_result(
                "WIDGET_SHOWN", "J'ai affiché les statistiques demandées sur l'interface, Monsieur.", ""
            )
            
        elif action in ("hide_cpu_widget", "hide_gpu_widget"):
            # Purger les métadonnées (ce qui provoque widget.hide() dans le HUD)
            self._status.set_metadata("telemetry_data", None)
            return ExecutionResult.success_result(
                "WIDGET_HIDDEN", "J'ai masqué l'interface télémétrique.", ""
            )
            
        return ExecutionResult.failure_result("UNKNOWN_ACTION", "", f"Action UI inconnue: {action}")
