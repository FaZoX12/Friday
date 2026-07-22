"""Mouse Tool - Contrôle de la souris."""

import logging
from typing import Any, Dict

import pyautogui

from ..agent.interfaces import ExecutionResult, RiskLevel
from .base_tool import BaseTool

logger = logging.getLogger(__name__)

# Configuration de sécurité PyAutoGUI
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.1


class MouseTool(BaseTool):
    """Outil de contrôle de la souris.

    Actions: move, click, double_click, right_click, scroll, drag.
    Niveau de risque: LOW (sauf drag qui peut être MEDIUM).
    """

    name = "mouse"
    description = "Contrôle la souris: déplacement, clic, scroll"
    risk_level = RiskLevel.LOW

    def _execute_impl(self, params: Dict[str, Any]) -> ExecutionResult:
        """Exécute l'action souris demandée."""
        action = params.get("action", "click")

        if action == "move":
            return self._move(params)
        elif action == "click":
            return self._click(params)
        elif action == "double_click":
            return self._double_click(params)
        elif action == "right_click":
            return self._right_click(params)
        elif action == "scroll":
            return self._scroll(params)
        elif action == "drag":
            return self._drag(params)
        else:
            return ExecutionResult.failure_result(
                "UNKNOWN_ACTION", "", f"Action souris inconnue: {action}"
            )

    def _move(self, params: Dict[str, Any]) -> ExecutionResult:
        x = params.get("x", 0)
        y = params.get("y", 0)
        duration = params.get("duration", 0.5)

        pyautogui.moveTo(x, y, duration=duration)
        logger.info(f"Souris déplacée à ({x}, {y})")

        return ExecutionResult.success_result(
            "MOUSE_MOVED", "", {"x": x, "y": y}
        )

    def _click(self, params: Dict[str, Any]) -> ExecutionResult:
        x = params.get("x")
        y = params.get("y")
        button = params.get("button", "left")

        if x is not None and y is not None:
            pyautogui.click(x, y, button=button)
        else:
            pyautogui.click(button=button)

        logger.info(f"Clic {button} effectué")
        return ExecutionResult.success_result("CLICK_SUCCESS", "", {"button": button})

    def _double_click(self, params: Dict[str, Any]) -> ExecutionResult:
        x = params.get("x")
        y = params.get("y")

        if x is not None and y is not None:
            pyautogui.doubleClick(x, y)
        else:
            pyautogui.doubleClick()

        return ExecutionResult.success_result("DOUBLE_CLICK_SUCCESS", "")

    def _right_click(self, params: Dict[str, Any]) -> ExecutionResult:
        x = params.get("x")
        y = params.get("y")

        if x is not None and y is not None:
            pyautogui.rightClick(x, y)
        else:
            pyautogui.rightClick()

        return ExecutionResult.success_result("RIGHT_CLICK_SUCCESS", "")

    def _scroll(self, params: Dict[str, Any]) -> ExecutionResult:
        amount = params.get("amount", 100)
        pyautogui.scroll(amount)
        return ExecutionResult.success_result("SCROLL_SUCCESS", "", {"amount": amount})

    def _drag(self, params: Dict[str, Any]) -> ExecutionResult:
        x1 = params.get("x1", 0)
        y1 = params.get("y1", 0)
        x2 = params.get("x2", 0)
        y2 = params.get("y2", 0)
        duration = params.get("duration", 0.5)

        pyautogui.moveTo(x1, y1)
        pyautogui.dragTo(x2, y2, duration=duration)

        return ExecutionResult.success_result("DRAG_SUCCESS", "", 
            {"from": (x1, y1), "to": (x2, y2)})

    def validate_params(self, params: Dict[str, Any]) -> bool:
        """Valide les paramètres avant exécution."""
        action = params.get("action", "")
        valid_actions = ["move", "click", "double_click", "right_click", "scroll", "drag"]
        return action in valid_actions
