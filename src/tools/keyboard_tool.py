"""Keyboard Tool - Contrôle du clavier."""

import logging
from typing import Any, Dict

import pyautogui

from ..agent.interfaces import ExecutionResult, RiskLevel
from .base_tool import BaseTool

logger = logging.getLogger(__name__)


class KeyboardTool(BaseTool):
    """Outil de contrôle du clavier.

    Actions: write, press, hotkey.
    Niveau de risque: MEDIUM (peut modifier du texte).
    """

    name = "keyboard"
    description = "Contrôle le clavier: écriture, touches, raccourcis"
    risk_level = RiskLevel.MEDIUM

    def _execute_impl(self, params: Dict[str, Any]) -> ExecutionResult:
        action = params.get("action", "write")

        if action == "write":
            return self._write(params)
        elif action == "press":
            return self._press(params)
        elif action == "hotkey":
            return self._hotkey(params)
        else:
            return ExecutionResult.failure_result(
                "UNKNOWN_ACTION", "", f"Action clavier inconnue: {action}"
            )

    def _write(self, params: Dict[str, Any]) -> ExecutionResult:
        text = params.get("text", "")
        interval = params.get("interval", 0.01)

        pyautogui.typewrite(text, interval=interval)
        logger.info(f"Texte tapé: {text[:50]}...")

        return ExecutionResult.success_result("TEXT_TYPED", "", {"length": len(text)})

    def _press(self, params: Dict[str, Any]) -> ExecutionResult:
        key = params.get("key", "")
        presses = params.get("presses", 1)

        for _ in range(presses):
            pyautogui.press(key)

        return ExecutionResult.success_result("KEY_PRESSED", "", {"key": key})

    def _hotkey(self, params: Dict[str, Any]) -> ExecutionResult:
        keys = params.get("keys", [])

        if not keys:
            return ExecutionResult.failure_result("NO_KEYS", "", "Aucune touche spécifiée")

        pyautogui.hotkey(*keys)
        logger.info(f"Raccourci: {'+'.join(keys)}")

        return ExecutionResult.success_result("HOTKEY_PRESSED", "", {"keys": keys})

    def validate_params(self, params: Dict[str, Any]) -> bool:
        action = params.get("action", "")
        valid_actions = ["write", "press", "hotkey"]
        return action in valid_actions
