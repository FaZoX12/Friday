"""HUD Side Panel — Panneau latéral de contrôle tactique.

Réplique le panneau gauche du HUD J.A.R.V.I.S. de référence :
sections catégorisées, boutons stylisés avec icônes, rétractable.
"""

import logging
from typing import Callable, Optional

from PySide6.QtCore import Qt, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame, QLabel, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from . import hud_styles as S

logger = logging.getLogger(__name__)

# Largeur du panneau
PANEL_WIDTH = 220


class SidePanel(QFrame):
    """Panneau latéral HUD rétractable avec sections de contrôle."""

    def __init__(
        self,
        kill_switch: Optional[Callable[[], None]] = None,
        parent: QWidget = None,
    ) -> None:
        super().__init__(parent)
        self._kill_switch = kill_switch
        self._expanded = True

        self.setFixedWidth(PANEL_WIDTH)
        self.setStyleSheet(S.SIDE_PANEL_BG)
        self._build_ui()

    def _build_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 12, 10, 12)
        main_layout.setSpacing(6)

        # ===== Titre =====
        title = QLabel("◆ CONTRÔLE_SYSTÈME // MENU")
        title.setFont(QFont(S.FONT_FAMILY_MONO, 10, QFont.Bold))
        title.setStyleSheet(f"color: {S.CYAN_NEON};")
        title.setWordWrap(True)
        main_layout.addWidget(title)

        # ===== Zone scrollable pour les boutons =====
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("background: transparent; border: none;")

        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(0, 4, 0, 4)
        self._content_layout.setSpacing(4)

        # --- INTELLIGENCE ARTIFICIELLE ---
        self._add_section("INTELLIGENCE ARTIFICIELLE")
        self._add_button("🧠  Remotion ASR")
        self._add_button("👁  Activer la Vision")

        # --- PERFORMANCES & ACCÈS ---
        self._add_section("PERFORMANCES & ACCÈS")
        self._add_button("⚡  GPU Boost", style=S.BUTTON_ACTIVE_ORANGE)
        self._add_button("⌨  Clavier Visuel")

        # --- OUTILS SYSTÈME ---
        self._add_section("OUTILS SYSTÈME")
        self._add_button("🔊  HUD Text (TTS)", style=S.BUTTON_ACTIVE_GREEN)
        self._add_button("🌀  Hologramme")
        self._add_button("📋  Liste Courses")
        self._add_button("🎬  Lecteur Vidéo / IPTV")
        self._add_button("🗑  Désinstallateur")
        self._add_button("🛡  Antivirus")
        self._add_button("🏠  Domotique")
        self._add_button("🔄  Vider Cache / Recharges")
        self._add_button("📜  Liste Commandes")
        self._add_button("🌐  Navigateur Sécurisé")
        self._add_button("🔧  Configuration API")
        self._add_button("⚙  Paramètres")

        self._content_layout.addStretch()

        scroll.setWidget(content)
        main_layout.addWidget(scroll, 1)

        # ===== Arrêt d'urgence =====
        kill_btn = QPushButton("🛑  ARRÊT D'URGENCE")
        kill_btn.setFixedHeight(36)
        kill_btn.setStyleSheet(S.BUTTON_DANGER)
        kill_btn.setCursor(Qt.PointingHandCursor)
        if self._kill_switch:
            kill_btn.clicked.connect(self._kill_switch)
        main_layout.addWidget(kill_btn)

        # ===== Version =====
        version = QLabel("VERSION 3.0")
        version.setStyleSheet(S.VERSION_LABEL)
        version.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(version)

    def _add_section(self, text: str) -> None:
        """Ajoute un titre de section néon."""
        label = QLabel(text)
        label.setStyleSheet(S.SECTION_LABEL)
        label.setContentsMargins(0, 8, 0, 2)
        self._content_layout.addWidget(label)

    def _add_button(self, text: str, style: str = "", callback=None) -> QPushButton:
        """Ajoute un bouton HUD stylisé."""
        btn = QPushButton(text)
        btn.setFixedHeight(32)
        btn.setCursor(Qt.PointingHandCursor)
        if style:
            btn.setStyleSheet(style)
        if callback:
            btn.clicked.connect(callback)
        self._content_layout.addWidget(btn)
        return btn

    def toggle(self) -> None:
        """Rétracte ou déploie le panneau avec animation."""
        target_width = 0 if self._expanded else PANEL_WIDTH
        anim = QPropertyAnimation(self, b"maximumWidth")
        anim.setDuration(250)
        anim.setStartValue(self.width())
        anim.setEndValue(target_width)
        anim.setEasingCurve(QEasingCurve.InOutCubic)
        anim.start()
        self._expanded = not self._expanded
        # Stocker la référence pour que l'animation ne soit pas GC
        self._anim = anim
