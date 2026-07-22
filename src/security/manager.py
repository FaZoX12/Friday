"""Security Manager - Contrôle toutes les actions."""

import logging
from typing import Any, Callable, Dict, List, Optional

from ..agent.interfaces import ExecutionResult, RiskLevel, Task

logger = logging.getLogger(__name__)


class SecurityManager:
    """Security Manager - Possède toujours le dernier mot.

    Responsabilité unique : autoriser ou refuser chaque action.
    Pipeline: Planner -> Execution Engine -> Security Manager -> Autoriser ? -> Tool
    """

    def __init__(self, config: Optional[Any] = None) -> None:
        self._config = config
        self._confirm_callback: Optional[Callable[[Task, RiskLevel], bool]] = None
        self._audit_log: List[Dict[str, Any]] = []
        self._session_permissions: Dict[str, float] = {}  # permission -> expiration_time
        self._protected_windows: List[str] = [
            "Bitwarden", "KeePass", "1Password", "LastPass",
            "Microsoft Account", "Windows Security", "Gestionnaire d'identifiants",
            "PayPal", "Banque", "Crédit", "Bancaire",
        ]

    def set_confirm_fn(self, callback: Callable[[Task, RiskLevel], bool]) -> None:
        """Définit la fonction de confirmation utilisateur.

        Args:
            callback: Fonction qui reçoit (task, risk_level) et retourne bool.
        """
        self._confirm_callback = callback
        logger.info("Fonction de confirmation configurée")

    def authorize(self, task: Task, risk_level: RiskLevel) -> bool:
        """Autorise ou refuse une action.

        Vérifie:
        - Permission
        - Niveau de risque
        - Fenêtre active sensible
        - Confirmation utilisateur si nécessaire

        Args:
            task: La tâche à autoriser.
            risk_level: Niveau de risque de l'outil.

        Returns:
            True si l'action est autorisée, False sinon.
        """
        # Vérifier les fenêtres protégées
        if self._is_protected_window_active():
            logger.warning("Fenêtre sensible détectée - Action bloquée")
            self._audit(task, risk_level, False, "Fenêtre protégée")
            return False

        # Vérifier les permissions temporaires
        tool_perm = f"tool.{task.tool_name}"
        if self._has_active_permission(tool_perm):
            self._audit(task, risk_level, True, "Permission active")
            return True

        # Vérifier le niveau de risque
        if risk_level == RiskLevel.LOW:
            self._audit(task, risk_level, True, "Auto-autorisé (LOW)")
            return True

        if risk_level == RiskLevel.MEDIUM:
            # Actions réversibles - autoriser avec audit
            self._audit(task, risk_level, True, "Auto-autorisé (MEDIUM)")
            return True

        # HIGH et CRITICAL nécessitent confirmation
        if risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL):
            if self._confirm_callback is None:
                logger.error("Confirmation requise mais aucun callback configuré")
                self._audit(task, risk_level, False, "Pas de callback")
                return False

            allowed = self._confirm_callback(task, risk_level)
            self._audit(task, risk_level, allowed, "Confirmation utilisateur")
            return allowed

        return False

    def _is_protected_window_active(self) -> bool:
        """Vérifie si une fenêtre sensible est active."""
        try:
            import pyautogui
            window = pyautogui.getActiveWindow()
            if window and window.title:
                title = window.title.lower()
                return any(pw.lower() in title for pw in self._protected_windows)
        except Exception:
            pass
        return False

    def _has_active_permission(self, permission: str) -> bool:
        """Vérifie si une permission temporaire est active."""
        import time
        if permission in self._session_permissions:
            return time.time() < self._session_permissions[permission]
        return False

    def grant_permission(self, permission: str, duration_seconds: float = 300) -> None:
        """Accorde une permission temporaire.

        Args:
            permission: Nom de la permission.
            duration_seconds: Durée de validité (défaut: 5 min).
        """
        import time
        self._session_permissions[permission] = time.time() + duration_seconds
        logger.info(f"Permission {permission} accordée pour {duration_seconds}s")

    def revoke_permission(self, permission: str) -> None:
        """Révoque une permission temporaire."""
        self._session_permissions.pop(permission, None)
        logger.info(f"Permission {permission} révoquée")

    def _audit(self, task: Task, risk: RiskLevel, allowed: bool, reason: str) -> None:
        """Enregistre une action dans le journal d'audit."""
        import time
        entry = {
            "timestamp": time.time(),
            "task_id": task.id,
            "tool": task.tool_name,
            "risk": risk.value,
            "allowed": allowed,
            "reason": reason,
        }
        self._audit_log.append(entry)
        logger.info(f"Audit: {task.tool_name} -> {'AUTORISÉ' if allowed else 'REFUSÉ'} ({reason})")

    def get_audit_log(self) -> List[Dict[str, Any]]:
        """Retourne le journal d'audit."""
        return list(self._audit_log)

    def emergency_stop(self) -> None:
        """Arrêt d'urgence - Kill Switch."""
        logger.critical("🛑 ARRÊT D'URGENCE ACTIVÉ")
        # Révoquer toutes les permissions
        self._session_permissions.clear()
        # Signaler l'arrêt d'urgence
        try:
            import pyautogui
            pyautogui.keyDown('esc')
            pyautogui.keyUp('esc')
        except Exception:
            pass
