"""System Tool - Contrôle du système Windows."""

import logging
import subprocess
from typing import Any, Dict

from ..agent.interfaces import ExecutionResult, RiskLevel
from .base_tool import BaseTool

logger = logging.getLogger(__name__)


class SystemTool(BaseTool):
    """Outil de contrôle système.

    Actions: launch_program, list_windows, screenshot.
    Niveau de risque: MEDIUM.
    """

    name = "system"
    description = "Contrôle système: lancer programmes, fenêtres, capture"
    risk_level = RiskLevel.MEDIUM

    def _execute_impl(self, params: Dict[str, Any]) -> ExecutionResult:
        action = params.get("action", "launch_program")

        if action == "launch_program":
            return self._launch_program(params)
        elif action == "list_windows":
            return self._list_windows(params)
        elif action == "screenshot":
            return self._screenshot(params)
        elif action == "volume":
            return self._volume(params)
        else:
            return ExecutionResult.failure_result(
                "UNKNOWN_ACTION", "", f"Action système inconnue: {action}"
            )

    def _launch_program(self, params: Dict[str, Any]) -> ExecutionResult:
        name = params.get("name", "")

        try:
            import os
            os.startfile(name)  # Windows
            logger.info(f"Programme lancé: {name}")
            return ExecutionResult.success_result("PROGRAM_LAUNCHED", "", {"name": name})
        except Exception as e:
            # Fallback avec subprocess
            try:
                subprocess.Popen(name, shell=True)
                return ExecutionResult.success_result("PROGRAM_LAUNCHED", "", {"name": name})
            except Exception as e2:
                return ExecutionResult.failure_result("LAUNCH_ERROR", "", f"{e}; {e2}")

    def _list_windows(self, params: Dict[str, Any]) -> ExecutionResult:
        try:
            import pyautogui
            windows = pyautogui.getAllWindows()

            window_list = [
                {
                    "title": w.title,
                    "left": w.left,
                    "top": w.top,
                    "width": w.width,
                    "height": w.height,
                    "isActive": w.isActive,
                }
                for w in windows if w.title
            ]

            return ExecutionResult.success_result(
                "WINDOWS_LISTED", "", {"windows": window_list, "count": len(window_list)}
            )
        except Exception as e:
            return ExecutionResult.failure_result("LIST_ERROR", "", str(e))

    def _screenshot(self, params: Dict[str, Any]) -> ExecutionResult:
        try:
            import pyautogui
            path = params.get("path", "screenshot.png")
            screenshot = pyautogui.screenshot(path)

            return ExecutionResult.success_result(
                "SCREENSHOT_TAKEN", "", {"path": path, "size": screenshot.size}
            )
        except Exception as e:
            return ExecutionResult.failure_result("SCREENSHOT_ERROR", "", str(e))

    def _volume(self, params: Dict[str, Any]) -> ExecutionResult:
        level = params.get("level", 50)

        try:
            from ctypes import cast, POINTER
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = cast(interface, POINTER(IAudioEndpointVolume))
            volume.SetMasterVolumeLevelScalar(level / 100, None)

            return ExecutionResult.success_result("VOLUME_SET", "", {"level": level})
        except ImportError:
            return ExecutionResult.failure_result(
                "VOLUME_ERROR", "", "pycaw non installé. pip install pycaw"
            )
        except Exception as e:
            return ExecutionResult.failure_result("VOLUME_ERROR", "", str(e))

    def validate_params(self, params: Dict[str, Any]) -> bool:
        action = params.get("action", "")
        valid_actions = ["launch_program", "list_windows", "screenshot", "volume"]
        return action in valid_actions
