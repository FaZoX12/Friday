import datetime
import locale
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel
from PySide6.QtGui import QFont

from . import hud_styles as S

class JarvisClock(QWidget):
    """Horloge moderne avec heure et date pour le HUD J.A.R.V.I.S."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        
        # Heure (Grande, bold, sans-serif)
        self.time_label = QLabel("00:00")
        self.time_label.setAlignment(Qt.AlignCenter)
        self.time_label.setStyleSheet(f"color: {S.TEXT_PRIMARY}; font-size: 56px; font-weight: bold; font-family: 'Century Gothic', 'Montserrat', 'Segoe UI', sans-serif;")
        
        # Date (Plus petite, majuscules, espacée)
        self.date_label = QLabel("JEUDI 01 JANVIER")
        self.date_label.setAlignment(Qt.AlignCenter)
        self.date_label.setStyleSheet(f"color: {S.TEXT_SECONDARY}; font-size: 14px; font-family: 'Century Gothic', 'Montserrat', 'Segoe UI', sans-serif; letter-spacing: 4px;")
        
        layout.addWidget(self.time_label)
        layout.addWidget(self.date_label)
        
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_time)
        self.timer.start(1000)
        self._update_time()

    def _update_time(self):
        try:
            locale.setlocale(locale.LC_TIME, 'fr_FR.utf8')
        except:
            pass
            
        now = datetime.datetime.now()
        self.time_label.setText(now.strftime("%H:%M"))
        # Ex: JEUDI 20 AVRIL
        date_str = now.strftime("%A %d %B").upper()
        self.date_label.setText(date_str)
