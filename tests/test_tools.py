"""Tests des outils."""

import pytest
from friday.tools.mouse_tool import MouseTool
from friday.tools.keyboard_tool import KeyboardTool
from friday.tools.registry import ToolRegistry


class TestMouseTool:
    """Tests de l'outil souris."""

    def test_validate_params(self):
        tool = MouseTool()
        assert tool.validate_params({"action": "click"}) is True
        assert tool.validate_params({"action": "invalid"}) is False

    def test_properties(self):
        tool = MouseTool()
        assert tool.name == "mouse"
        assert tool.risk_level.value == "low"


class TestKeyboardTool:
    """Tests de l'outil clavier."""

    def test_validate_params(self):
        tool = KeyboardTool()
        assert tool.validate_params({"action": "write"}) is True
        assert tool.validate_params({"action": "invalid"}) is False


class TestToolRegistry:
    """Tests du registre d'outils."""

    def test_register_and_get(self):
        registry = ToolRegistry()
        tool = MouseTool()
        registry.register(tool)

        assert registry.has_tool("mouse") is True
        assert registry.get_tool("mouse") == tool

    def test_list_tools(self):
        registry = ToolRegistry()
        registry.register(MouseTool())
        registry.register(KeyboardTool())

        tools = registry.list_tools()
        assert len(tools) == 2

    def test_unknown_tool(self):
        registry = ToolRegistry()

        with pytest.raises(KeyError):
            registry.get_tool("unknown")
