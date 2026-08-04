"""Telemetry Tool - Affiche les informations système (CPU/GPU) sur le HUD."""

import logging
from typing import Any, Dict
import psutil

from ..agent.interfaces import ExecutionResult, RiskLevel
from .base_tool import BaseTool

logger = logging.getLogger(__name__)

class TelemetryTool(BaseTool):
    """Outil permettant à Friday d'afficher des données système sur le HUD."""

    name = "telemetry"
    description = (
        "Affiche ou masque les informations de télémétrie matérielle (CPU, GPU, RAM) directement sur le HUD PySide6. "
        "Cet outil lit les données système via psutil/wmi/nvidia-smi et met à jour les métadonnées du StatusProvider pour le HUD.\n\n"
        "--- MODES DISPONIBLES ---\n"
        "- 'cpu' : Affiche uniquement le widget CPU (usage + température) sur le HUD.\n"
        "- 'gpu' : Affiche uniquement le widget GPU (usage + température) sur le HUD.\n"
        "- 'both' : Affiche les deux widgets CPU et GPU simultanément.\n"
        "- 'hide' : Masque TOUS les widgets de télémétrie du HUD.\n\n"
        "--- EXEMPLES D'ORDRES VOCAUX TRAITÉS ---\n"
        "- \"Affiche la température du CPU\" → mode=\"cpu\"\n"
        "- \"Masque les stats\" → mode=\"hide\"\n"
        "- \"Montre le GPU\" → mode=\"gpu\"\n\n"
        "--- INTERDICTION ABSOLUE ---\n"
        "Pour afficher/masquer la télémétrie : N'utilise JAMAIS system/launch_program (Taskmgr.exe), system/analyze_screen, ou system/kill_process. Ces widgets sont des composants PySide6 internes contrôlés via les métadonnées du StatusProvider."
    )
    risk_level = RiskLevel.LOW

    def __init__(self, status_provider: Any = None) -> None:
        super().__init__()
        self._status = status_provider

    def set_status_provider(self, status_provider: Any) -> None:
        self._status = status_provider

    def validate_params(self, params: Dict[str, Any]) -> bool:
        if "mode" not in params:
            return False
        return True

    def _get_cpu_temp(self) -> float:
        """Tente d'obtenir la température du CPU de manière portable."""
        cpu_temp = 0.0
        try:
            import wmi
            w = wmi.WMI(namespace=r"root\wmi")
            temp_info = w.MSAcpi_ThermalZoneTemperature()
            if temp_info:
                cpu_temp = (temp_info[0].CurrentTemperature / 10.0) - 273.15
        except Exception:
            pass
        
        if cpu_temp == 0.0:
            try:
                if hasattr(psutil, "sensors_temperatures"):
                    temps = psutil.sensors_temperatures()
                    if temps and "coretemp" in temps:
                        cpu_temp = temps["coretemp"][0].current
            except Exception:
                pass
                
        return cpu_temp

    def _execute_impl(self, params: Dict[str, Any]) -> ExecutionResult:
        if not self._status:
            return ExecutionResult.failure_result("NO_STATUS", "", "StatusProvider manquant.")

        mode = params.get("mode", "both")
        
        # --- Commande de Masquage ---
        if mode == "hide":
            self._status.set_metadata("telemetry_data", None)
            return ExecutionResult.success_result(
                "TELEMETRY_HIDDEN",
                "J'ai retiré les statistiques de l'écran, Monsieur.",
                {"action": "hide"}
            )
            
        cpu_usage = psutil.cpu_percent(interval=0.5)
        cpu_temp = self._get_cpu_temp()
        
        # GPU : nvidia-smi autonome (sans pynvml)
        gpu_usage = 0.0
        gpu_temp = 0.0
        try:
            import subprocess
            output = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=temperature.gpu,utilization.gpu", "--format=csv,noheader"],
                text=True
            )
            parts = output.strip().split(',')
            if len(parts) >= 2:
                gpu_temp = float(parts[0].strip())
                gpu_usage = float(parts[1].replace('%', '').strip())
        except Exception as e:
            logger.warning(f"Erreur lecture GPU (nvidia-smi absent): {e}")
            
        data = {
            "show_cpu": mode in ("cpu", "both"),
            "show_gpu": mode in ("gpu", "both"),
            "cpu_usage": cpu_usage,
            "cpu_temp": cpu_temp,
            "gpu_usage": gpu_usage,
            "gpu_temp": gpu_temp,
        }
        
        self._status.set_metadata("telemetry_data", data)
        
        # Annonce vocale
        if mode == "cpu":
            msg = f"Voici les statistiques. Le processeur central est à {cpu_usage}% de charge"
            if cpu_temp > 0:
                msg += f" pour {cpu_temp} degrés"
            msg += "."
        elif mode == "gpu":
            msg = f"Très bien. La carte graphique est à {gpu_usage}% d'utilisation"
            if gpu_temp > 0:
                msg += f" et {gpu_temp} degrés"
            msg += "."
        else:
            msg = "J'ai affiché les statistiques globales de votre système à l'écran, Boss."
        
        return ExecutionResult.success_result(
            "TELEMETRY_DISPLAYED",
            msg,
            data
        )
