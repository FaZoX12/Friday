"""Diagnostic Tool - Surveillance et analyse du système (J.A.R.V.I.S.).

Outil permettant à Friday de surveiller l'état du PC (CPU, RAM, GPU RTX),
d'analyser le réseau et de lister les processus actifs.
"""

import logging
import socket
import subprocess
from typing import Any, Dict

from ..agent.interfaces import ExecutionResult, RiskLevel
from .base_tool import BaseTool

logger = logging.getLogger(__name__)


class DiagnosticTool(BaseTool):
    """Outil de diagnostic système et réseau.

    Actions: system_status, process_list, network_scan.
    Niveau de risque: LOW.
    """

    name = "diagnostic"
    description = (
        "Diagnostic système brut (retourne du JSON) : état du CPU, de la RAM, GPU NVIDIA, processus et réseau. "
        "Pour AFFICHER ou MASQUER les températures sur le HUD holographique, utilise les actions dédiées ci-dessous.\n\n"
        "--- ACTIONS DISPONIBLES ---\n"
        "- 'system_status' : Retourne l'état complet du système (CPU, RAM, GPU).\n"
        "- 'get_cpu_temperature' : Lit la température CPU et affiche le widget sur le HUD.\n"
        "- 'get_gpu_temperature' : Lit la température GPU et affiche le widget sur le HUD.\n"
        "- 'hide_cpu_widget' : UTILISE CETTE ACTION pour masquer/fermer le widget CPU du HUD. N'utilise JAMAIS analyze_screen ou kill_process pour fermer un widget UI.\n"
        "- 'hide_gpu_widget' : UTILISE CETTE ACTION pour masquer/fermer le widget GPU du HUD. N'utilise JAMAIS analyze_screen ou kill_process pour fermer un widget UI.\n"
        "- 'process_list' : Liste les processus actifs.\n"
        "- 'network_scan' : Teste la connectivité réseau.\n\n"
        "--- EXEMPLES D'ORDRES VOCAUX TRAITÉS ---\n"
        "- \"Affiche la température du CPU\" → action=\"get_cpu_temperature\"\n"
        "- \"Masque le widget CPU\" → action=\"hide_cpu_widget\"\n"
        "- \"Quelle est la température du GPU\" → action=\"get_gpu_temperature\"\n\n"
        "--- INTERDICTION ABSOLUE ---\n"
        "Pour masquer un widget de température : N'utilise JAMAIS system/analyze_screen pour \"identifier\" quel processus ferme, ni system/kill_process pour tuer python.exe. Utilise exclusivement hide_cpu_widget ou hide_gpu_widget."
    )
    risk_level = RiskLevel.LOW

    def __init__(self, status_provider: Any = None) -> None:
        super().__init__()
        self._status = status_provider

    def _execute_impl(self, params: Dict[str, Any]) -> ExecutionResult:
        action = params.get("action", "system_status")

        if action in ("system_status", "get_cpu_temperature", "get_gpu_temperature"):
            return self._system_status(params)
        elif action in ("hide_cpu_widget", "hide_gpu_widget"):
            if self._status:
                self._status.set_metadata("telemetry_data", None)
            return ExecutionResult.success_result(
                "TELEMETRY_HIDDEN", "J'ai retiré le widget de température de l'interface, Monsieur.", {"action": action}
            )
        elif action == "process_list":
            return self._process_list(params)
        elif action == "network_scan":
            return self._network_scan(params)
        else:
            return ExecutionResult.failure_result(
                "UNKNOWN_ACTION", "", f"Action de diagnostic inconnue: {action}"
            )

    def _system_status(self, params: Dict[str, Any]) -> ExecutionResult:
        try:
            import psutil
        except ImportError:
            return ExecutionResult.failure_result(
                "MISSING_DEPENDENCY", "", "Le module psutil n'est pas installé."
            )

        cpu_percent = psutil.cpu_percent(interval=1.0)
        ram = psutil.virtual_memory()
        
        status = {
            "cpu_usage_percent": cpu_percent,
            "ram_total_gb": round(ram.total / (1024**3), 2),
            "ram_used_gb": round(ram.used / (1024**3), 2),
            "ram_percent": ram.percent,
        }

        # Tentative de récupération des stats GPU NVIDIA via nvidia-smi (Zéro dépendance)
        try:
            import subprocess
            output = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=name,temperature.gpu,utilization.gpu,utilization.memory,memory.used,memory.total", "--format=csv,noheader"],
                text=True
            )
            parts = output.strip().split(',')
            if len(parts) >= 6:
                status["gpu"] = {
                    "name": parts[0].strip(),
                    "temperature_celsius": float(parts[1].strip()),
                    "gpu_utilization_percent": float(parts[2].replace('%', '').strip()),
                    "memory_utilization_percent": float(parts[3].replace('%', '').strip()),
                    "memory_used_mb": float(parts[4].replace('MiB', '').strip()),
                    "memory_total_mb": float(parts[5].replace('MiB', '').strip())
                }
        except Exception as e:
            status["gpu"] = {"error": f"Impossible de lire le GPU via nvidia-smi: {str(e)}"}

        # Si l'agent a utilisé get_cpu_temperature ou get_gpu_temperature, on affiche le widget
        action = params.get("action", "system_status")
        if self._status and action in ("get_cpu_temperature", "get_gpu_temperature", "system_status"):
            # Obtenir le CPU temp via la logique WMI ou psutil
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
                
            gpu_temp = status.get("gpu", {}).get("temperature_celsius", 0.0)
            gpu_usage = status.get("gpu", {}).get("gpu_utilization_percent", 0.0)
            
            telemetry_data = {
                "show_cpu": action in ("get_cpu_temperature", "system_status"),
                "show_gpu": action in ("get_gpu_temperature", "system_status"),
                "cpu_usage": cpu_percent,
                "cpu_temp": cpu_temp,
                "gpu_usage": gpu_usage,
                "gpu_temp": gpu_temp,
            }
            self._status.set_metadata("telemetry_data", telemetry_data)
            
            # Annonce vocale
            if action == "get_cpu_temperature":
                msg = f"L'interface a été mise à jour. Le CPU est actuellement à {cpu_percent}% de charge"
                if cpu_temp > 0:
                    msg += f" et à {cpu_temp} degrés"
                msg += ", Monsieur."
            elif action == "get_gpu_temperature":
                msg = f"Le widget a été affiché. Le GPU est à {gpu_usage}% de charge"
                if gpu_temp > 0:
                    msg += f" et {gpu_temp} degrés"
                msg += ", Boss."
            else:
                msg = "L'affichage des télémétries a été activé sur le HUD."
                
            return ExecutionResult.success_result("SYSTEM_STATUS_OK", msg, status)

        return ExecutionResult.success_result(
            "SYSTEM_STATUS_OK", "Analyse système terminée.", status
        )

    def _process_list(self, params: Dict[str, Any]) -> ExecutionResult:
        try:
            import psutil
        except ImportError:
            return ExecutionResult.failure_result(
                "MISSING_DEPENDENCY", "", "psutil manquant."
            )

        limit = params.get("limit", 10)
        processes = []

        try:
            for proc in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_info']):
                try:
                    processes.append({
                        "pid": proc.info['pid'],
                        "name": proc.info['name'],
                        "cpu_percent": proc.info['cpu_percent'] or 0.0,
                        "memory_mb": proc.info['memory_info'].rss / (1024 * 1024) if proc.info['memory_info'] else 0.0
                    })
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

            # Trier par consommation mémoire
            processes = sorted(processes, key=lambda p: p['memory_mb'], reverse=True)[:limit]
            
            return ExecutionResult.success_result(
                "PROCESS_LIST_OK", "", {"top_processes": processes}
            )
        except Exception as e:
            return ExecutionResult.failure_result("PROCESS_ERROR", "", str(e))

    def _network_scan(self, params: Dict[str, Any]) -> ExecutionResult:
        target = params.get("target", "8.8.8.8")
        
        results = {
            "local_ip": self._get_local_ip(),
            "internet_connected": False,
            "ping_target": target,
        }

        # Test de connexion rapide
        try:
            # On ping Google DNS pour vérifier la connectivité WAN
            output = subprocess.run(
                ["ping", "-n", "1", "-w", "1000", target],
                capture_output=True, text=True
            )
            if output.returncode == 0:
                results["internet_connected"] = True
                # Extraire le temps de réponse basique
                for line in output.stdout.split('\n'):
                    if "temps=" in line.lower() or "time=" in line.lower():
                        results["ping_details"] = line.strip()
                        break
        except Exception as e:
            results["error"] = str(e)

        return ExecutionResult.success_result(
            "NETWORK_SCAN_OK", "", results
        )

    def _get_local_ip(self) -> str:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            # N'a pas besoin d'être joignable
            s.connect(('10.255.255.255', 1))
            IP = s.getsockname()[0]
        except Exception:
            IP = '127.0.0.1'
        finally:
            s.close()
        return IP

    def validate_params(self, params: Dict[str, Any]) -> bool:
        action = params.get("action", "system_status")
        valid_actions = ["system_status", "process_list", "network_scan", "get_cpu_temperature", "get_gpu_temperature", "hide_cpu_widget", "hide_gpu_widget"]
        return action in valid_actions
