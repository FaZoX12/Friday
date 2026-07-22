"""Plugin Example - Plugin de démonstration.

Ce plugin montre comment créer un plugin pour Friday V2.
"""

from friday.plugins import FridayPlugin
from friday.tools.base_tool import BaseTool
from friday.agent.interfaces import ExecutionResult, RiskLevel


class ExampleTool(BaseTool):
    """Outil exemple fourni par le plugin."""

    name = "example_hello"
    description = "Dit bonjour depuis un plugin"
    risk_level = RiskLevel.LOW

    def _execute_impl(self, params):
        name = params.get("name", "monde")
        return ExecutionResult.success_result(
            "HELLO", "", {"message": f"Bonjour {name} depuis le plugin Example!"}
        )

    def validate_params(self, params):
        return True


class ExamplePlugin(FridayPlugin):
    """Plugin de démonstration."""

    name = "example"
    version = "1.0.0"
    description = "Plugin exemple pour Friday V2"
    author = "FaZoX"

    def initialize(self):
        print("✅ Plugin Example initialisé!")

    def shutdown(self):
        print("👋 Plugin Example arrêté")

    def get_tools(self):
        return [ExampleTool()]
