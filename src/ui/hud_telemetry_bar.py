"""HUD Telemetry Bar — Horloge + CPU/RAM temps réel.

Barre supérieure centrée avec encadrement néon, style tableau de bord tactique.
Met à jour CPU/RAM via psutil toutes les secondes.
"""

import logging
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QPainter, QColor, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import hud_styles as S

logger = logging.getLogger(__name__)


class TelemetryBar(QFrame):
    """Barre de télémétrie HUD avec horloge et stats système."""

    def __init__(self, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(80)
        self.setStyleSheet(S.TELEMETRY_BOX)
        self._build_ui()

        # Timer de mise à jour
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._update_data)
        self._timer.start(1000)

        self._update_data()

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 8, 20, 8)
        layout.setSpacing(0)

        # ===== CPU (gauche) =====
        cpu_container = QVBoxLayout()
        cpu_container.setSpacing(2)
        cpu_container.setAlignment(Qt.AlignCenter)

        self._cpu_value = QLabel("0%")
        self._cpu_value.setFont(QFont(S.FONT_FAMILY_MONO, 18, QFont.Bold))
        self._cpu_value.setStyleSheet(f"color: {S.CYAN_NEON};")
        self._cpu_value.setAlignment(Qt.AlignCenter)

        cpu_label = QLabel("CPU_USAGE")
        cpu_label.setFont(QFont(S.FONT_FAMILY_MONO, 8))
        cpu_label.setStyleSheet(f"color: {S.TEXT_DIM};")
        cpu_label.setAlignment(Qt.AlignCenter)

        self._cpu_bar = ProgressNeon(self)
        self._cpu_bar.setFixedSize(100, 4)

        cpu_container.addWidget(self._cpu_value)
        cpu_container.addWidget(self._cpu_bar)
        cpu_container.addWidget(cpu_label)

        # ===== Horloge (centre) =====
        clock_container = QVBoxLayout()
        clock_container.setSpacing(0)
        clock_container.setAlignment(Qt.AlignCenter)

        system_label = QLabel("◆ SYSTÈME")
        system_label.setFont(QFont(S.FONT_FAMILY_MONO, 8))
        system_label.setStyleSheet(f"color: {S.TEXT_DIM};")
        system_label.setAlignment(Qt.AlignCenter)

        self._clock = QLabel("00:00:00")
        self._clock.setFont(QFont(S.FONT_FAMILY_MONO, S.FONT_SIZE_CLOCK, QFont.Bold))
        self._clock.setStyleSheet(f"color: {S.CYAN_NEON};")
        self._clock.setAlignment(Qt.AlignCenter)

        date_label_text = time.strftime("%d/%m/%Y")
        self._date_label = QLabel(date_label_text)
        self._date_label.setFont(QFont(S.FONT_FAMILY_MONO, 9))
        self._date_label.setStyleSheet(f"color: {S.TEXT_DIM};")
        self._date_label.setAlignment(Qt.AlignCenter)

        clock_container.addWidget(system_label)
        clock_container.addWidget(self._clock)
        clock_container.addWidget(self._date_label)

        # ===== RAM (droite) =====
        ram_container = QVBoxLayout()
        ram_container.setSpacing(2)
        ram_container.setAlignment(Qt.AlignCenter)

        self._ram_value = QLabel("0%")
        self._ram_value.setFont(QFont(S.FONT_FAMILY_MONO, 18, QFont.Bold))
        self._ram_value.setStyleSheet(f"color: {S.CYAN_NEON};")
        self._ram_value.setAlignment(Qt.AlignCenter)

        ram_label = QLabel("RAM_USAGE")
        ram_label.setFont(QFont(S.FONT_FAMILY_MONO, 8))
        ram_label.setStyleSheet(f"color: {S.TEXT_DIM};")
        ram_label.setAlignment(Qt.AlignCenter)

        self._ram_bar = ProgressNeon(self)
        self._ram_bar.setFixedSize(100, 4)

        ram_container.addWidget(self._ram_value)
        ram_container.addWidget(self._ram_bar)
        ram_container.addWidget(ram_label)

        # ===== Assembly =====
        layout.addStretch(1)
        layout.addLayout(cpu_container)
        layout.addSpacing(40)
        layout.addLayout(clock_container)
        layout.addSpacing(40)
        layout.addLayout(ram_container)
        layout.addStretch(1)

    def _update_data(self) -> None:
        """Met à jour horloge et stats système."""
        # Horloge
        self._clock.setText(time.strftime("%H:%M:%S"))
        self._date_label.setText(time.strftime("%d/%m/%Y"))

        # CPU / RAM via psutil
        try:
            import psutil
            cpu = psutil.cpu_percent(interval=0)
            ram = psutil.virtual_memory().percent
        except ImportError:
            cpu, ram = 0.0, 0.0
        except Exception:
            cpu, ram = 0.0, 0.0

        self._cpu_value.setText(f"{cpu:.0f}%")
        self._cpu_bar.set_value(cpu / 100.0)

        self._ram_value.setText(f"{ram:.0f}%")
        self._ram_bar.set_value(ram / 100.0)


class ProgressNeon(QWidget):
    """Mini barre de progression néon cyan."""

    def __init__(self, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._value = 0.0

    def set_value(self, v: float) -> None:
        self._value = max(0.0, min(1.0, v))
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        w, h = self.width(), self.height()

        # Fond
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(S.CYAN_DIM))
        p.drawRoundedRect(0, 0, w, h, h // 2, h // 2)

        # Remplissage
        fill_w = int(w * self._value)
        if fill_w > 0:
            color = QColor(S.CYAN_NEON) if self._value < 0.8 else QColor(S.RED_ALERT)
            p.setBrush(color)
            p.drawRoundedRect(0, 0, fill_w, h, h // 2, h // 2)

        p.end()
