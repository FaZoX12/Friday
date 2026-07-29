"""HUD Status Ring — Indicateur de statut et texte sous la sphère.

Affiche l'état actuel de Friday (ÉCOUTE, TRAITEMENT, PARLE…) avec
un indicateur pulsant et les derniers messages en guise de sous-titre.
"""

import logging
import math
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import hud_styles as S

logger = logging.getLogger(__name__)


class StatusRing(QWidget):
    """Indicateur de statut pulsant + texte de statut sous la sphère."""

    def __init__(self, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(100)
        self._state = "idle"          # idle | listening | processing | speaking
        self._last_message = ""       # Dernier message Friday ou utilisateur
        self._pulse_phase = 0.0

        self._build_ui()

        # Timer pour l'animation de pulsation
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)  # ~30fps pour l'indicateur

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignCenter)

        # Icônes micro + stop
        btn_layout = QHBoxLayout()
        btn_layout.setAlignment(Qt.AlignCenter)
        btn_layout.setSpacing(16)

        self._mic_indicator = PulsingDot(self)
        self._mic_indicator.setFixedSize(44, 44)
        btn_layout.addWidget(self._mic_indicator)

        layout.addLayout(btn_layout)

        # Texte de statut
        self._status_label = QLabel("ÉCOUTE")
        self._status_label.setFont(QFont(S.FONT_FAMILY_MONO, 11, QFont.Bold))
        self._status_label.setStyleSheet(S.STATUS_TEXT)
        self._status_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._status_label)

        # Sous-titre (dernier message)
        self._subtitle = QLabel("")
        self._subtitle.setFont(QFont(S.FONT_FAMILY_UI, 10))
        self._subtitle.setStyleSheet(f"color: {S.TEXT_SECONDARY};")
        self._subtitle.setAlignment(Qt.AlignCenter)
        self._subtitle.setWordWrap(True)
        self._subtitle.setMaximumWidth(600)
        layout.addWidget(self._subtitle)

    def set_state(self, state: str) -> None:
        """Met à jour l'état visuel : idle | listening | processing | speaking."""
        self._state = state
        state_map = {
            "idle": ("ÉCOUTE", S.CYAN_NEON),
            "listening": ("🎤 ÉCOUTE EN COURS...", S.CYAN_BRIGHT),
            "processing": ("⚙ TRAITEMENT...", S.ORANGE_ACCENT),
            "speaking": ("🔊 FRIDAY PARLE...", S.GREEN_ACCENT),
        }
        text, color = state_map.get(state, ("ÉCOUTE", S.CYAN_NEON))
        self._status_label.setText(text)
        self._status_label.setStyleSheet(f"color: {color}; font-size: 11px; font-family: '{S.FONT_FAMILY_MONO}'; font-weight: bold;")
        self._mic_indicator.set_color(color)

    def set_message(self, text: str) -> None:
        """Affiche un message en sous-titre (dernier ordre vocal ou réponse)."""
        if text and len(text) > 100:
            text = text[:97] + "..."
        self._last_message = text
        self._subtitle.setText(text)

    def _tick(self) -> None:
        self._pulse_phase += 0.033
        self._mic_indicator.set_phase(self._pulse_phase)
        self._mic_indicator.set_active(self._state in ("listening", "speaking"))


class PulsingDot(QWidget):
    """Point pulsant (micro/indicateur) avec glow animé."""

    def __init__(self, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._phase = 0.0
        self._active = False
        self._color = S.CYAN_NEON

    def set_phase(self, phase: float) -> None:
        self._phase = phase
        self.update()

    def set_active(self, active: bool) -> None:
        self._active = active

    def set_color(self, color: str) -> None:
        self._color = color

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        cx, cy = self.width() / 2, self.height() / 2
        color = QColor(self._color)

        # Glow pulsant
        if self._active:
            pulse = 0.4 + 0.6 * abs(math.sin(self._phase * 3.0))
        else:
            pulse = 0.3 + 0.1 * math.sin(self._phase * 1.5)

        # Cercle externe (glow)
        glow_r = 18
        glow_color = QColor(color)
        glow_color.setAlphaF(pulse * 0.25)
        p.setPen(Qt.NoPen)
        p.setBrush(glow_color)
        p.drawEllipse(int(cx - glow_r), int(cy - glow_r), glow_r * 2, glow_r * 2)

        # Anneau
        ring_color = QColor(color)
        ring_color.setAlphaF(pulse * 0.7)
        pen = QPen(ring_color, 2)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(int(cx - 14), int(cy - 14), 28, 28)

        # Point central
        core_r = 6
        core_color = QColor(color)
        core_color.setAlphaF(min(1.0, pulse + 0.3))
        p.setPen(Qt.NoPen)
        p.setBrush(core_color)
        p.drawEllipse(int(cx - core_r), int(cy - core_r), core_r * 2, core_r * 2)

        # Symbole micro
        p.setPen(QPen(QColor(S.BG_BLACK), 1.5))
        p.drawLine(int(cx), int(cy - 3), int(cx), int(cy + 2))
        p.drawArc(int(cx - 3), int(cy - 5), 6, 6, 0, 180 * 16)

        p.end()
