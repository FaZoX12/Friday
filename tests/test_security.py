"""Tests du Security Manager."""

import pytest
from friday.security.manager import SecurityManager
from friday.agent.interfaces import Task, RiskLevel


class TestSecurityManager:
    """Tests de la sécurité."""

    def test_low_risk_auto_authorized(self):
        sm = SecurityManager()
        task = Task(id="t1", description="Test", tool_name="mouse")

        assert sm.authorize(task, RiskLevel.LOW) is True

    def test_critical_requires_confirmation(self):
        sm = SecurityManager()
        task = Task(id="t1", description="Test", tool_name="system")

        # Sans callback de confirmation, doit refuser
        assert sm.authorize(task, RiskLevel.CRITICAL) is False

    def test_confirmation_callback(self):
        sm = SecurityManager()
        sm.set_confirm_fn(lambda task, risk: True)

        task = Task(id="t1", description="Test", tool_name="system")
        assert sm.authorize(task, RiskLevel.HIGH) is True

    def test_audit_log(self):
        sm = SecurityManager()
        task = Task(id="t1", description="Test", tool_name="mouse")

        sm.authorize(task, RiskLevel.LOW)
        log = sm.get_audit_log()

        assert len(log) == 1
        assert log[0]["tool"] == "mouse"
        assert log[0]["allowed"] is True
