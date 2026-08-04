"""Virtual Keyboard - Clavier holographique AZERTY premium + barre de saisie.

Refonte v2.0 — Design inspiré du style holographique de référence :
- Touches fines, translucides, bordures luminescentes cyan
- Grille AZERTY complète avec rangée de chiffres
- Barre de saisie intégrée au sommet, synchronisée avec le clavier physique
- Effets de pulsation subtils et mise en surbrillance sur frappe
- Rendu 100% vectoriel QPainter (GPU-accelerated)
"""

import ctypes
import logging
import math
import string
from PySide6.QtCore import Qt, QTimer, QRectF, Signal, QPointF
from PySide6.QtGui import (
    QPainter, QColor, QPen, QFont, QPainterPath,
    QLinearGradient, QRadialGradient, QBrush,
)
from PySide6.QtWidgets import QWidget

logger = logging.getLogger(__name__)

# ========================== VIRTUAL KEY CODES ==========================
VK_MAP = {
    # Row 0: chiffres
    '1': 0x31, '2': 0x32, '3': 0x33, '4': 0x34, '5': 0x35,
    '6': 0x36, '7': 0x37, '8': 0x38, '9': 0x39, '0': 0x30,
    # Row 1: AZERTY top
    'A': 0x41, 'Z': 0x5A, 'E': 0x45, 'R': 0x52, 'T': 0x54,
    'Y': 0x59, 'U': 0x55, 'I': 0x49, 'O': 0x4F, 'P': 0x50,
    # Row 2: home
    'Q': 0x51, 'S': 0x53, 'D': 0x44, 'F': 0x46, 'G': 0x47,
    'H': 0x48, 'J': 0x4A, 'K': 0x4B, 'L': 0x4C, 'M': 0x4D,
    # Row 3: bottom
    'W': 0x57, 'X': 0x58, 'C': 0x43, 'V': 0x56, 'B': 0x42, 'N': 0x4E,
    # Spéciaux
    'TAB': 0x09, 'CAPS': 0x14, 'SHIFT': 0x10,
    'ESPACE': 0x20, 'ENTREE': 0x0D, 'BACK': 0x08,
}

# Layout AZERTY complet — chaque rangée = [(label, span)]
# span = nombre de "unités" de largeur (1 = une touche standard)
AZERTY_LAYOUT = [
    # Row 0: chiffres
    [('1', 1), ('2', 1), ('3', 1), ('4', 1), ('5', 1),
     ('6', 1), ('7', 1), ('8', 1), ('9', 1), ('0', 1), ('BACK', 1.5)],
    # Row 1: lettres haut
    [('TAB', 1.3), ('A', 1), ('Z', 1), ('E', 1), ('R', 1), ('T', 1),
     ('Y', 1), ('U', 1), ('I', 1), ('O', 1), ('P', 1)],
    # Row 2: home row
    [('CAPS', 1.6), ('Q', 1), ('S', 1), ('D', 1), ('F', 1), ('G', 1),
     ('H', 1), ('J', 1), ('K', 1), ('L', 1), ('M', 1)],
    # Row 3: bottom
    [('SHIFT', 2.0), ('W', 1), ('X', 1), ('C', 1), ('V', 1), ('B', 1), ('N', 1)],
    # Row 4: space
    [('ESPACE', 7), ('ENTREE', 3)],
]


class VirtualKeyboard(QWidget):
    """Clavier holographique AZERTY interactif avec barre de saisie intégrée."""

    enter_pressed = Signal()
    text_changed = Signal(str)  # Signal émis quand le texte saisi change

    def __init__(self, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(Qt.SubWindow)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        self._key_states = {}
        for row in AZERTY_LAYOUT:
            for label, _ in row:
                self._key_states[label] = False

        # Texte saisi par l'utilisateur
        self._input_text = ""
        self._cursor_blink = True

        # Effet holographique
        self.glow_phase = 0.0

        # Timer d'animation globale (glow + cursor blink)
        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._update_anim)
        self._anim_timer.start(50)

        # Timer de polling clavier haute fréquence (60 FPS)
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._poll_keyboard)
        self._poll_timer.start(16)

        self._enter_was_pressed = False
        self._prev_key_states = {k: False for k in self._key_states}

    def clear_text(self) -> None:
        """Efface le texte de la barre de saisie."""
        self._input_text = ""
        self.text_changed.emit(self._input_text)
        self.update()

    def get_text(self) -> str:
        """Retourne le texte actuellement saisi."""
        return self._input_text

    def _update_anim(self) -> None:
        self.glow_phase += 0.08
        self._cursor_blink = not self._cursor_blink if int(self.glow_phase * 10) % 10 == 0 else self._cursor_blink
        self.update()

    def _poll_keyboard(self) -> None:
        """Sonde l'état des touches physiques via l'API Win32."""
        changed = False
        enter_now_pressed = False

        for key, vk in VK_MAP.items():
            is_pressed = (ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000) != 0

            if self._key_states.get(key) != is_pressed:
                # Détection front montant (touche vient d'être pressée)
                if is_pressed and not self._prev_key_states.get(key, False):
                    self._on_key_down(key)

                self._key_states[key] = is_pressed
                changed = True

            self._prev_key_states[key] = is_pressed

            if key == 'ENTREE' and is_pressed:
                enter_now_pressed = True

        if enter_now_pressed and not self._enter_was_pressed:
            self.enter_pressed.emit()

        self._enter_was_pressed = enter_now_pressed

        if changed:
            self.update()

    def _on_key_down(self, key: str) -> None:
        """Appelé lors du front montant d'une touche."""
        if key == 'BACK':
            if self._input_text:
                self._input_text = self._input_text[:-1]
                self.text_changed.emit(self._input_text)
        elif key == 'ESPACE':
            self._input_text += ' '
            self.text_changed.emit(self._input_text)
        elif key == 'ENTREE':
            pass  # Géré par le signal enter_pressed
        elif key in ('TAB', 'CAPS', 'SHIFT'):
            pass  # Modificateurs, pas de saisie
        elif len(key) == 1:
            self._input_text += key.lower()
            self.text_changed.emit(self._input_text)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)

        w = self.width()
        h = self.height()

        # ==================== FOND SEMI-TRANSPARENT ====================
        # Dégradé vertical sombre
        bg_grad = QLinearGradient(0, 0, 0, h)
        bg_grad.setColorAt(0, QColor(5, 15, 30, 180))
        bg_grad.setColorAt(0.3, QColor(2, 8, 20, 200))
        bg_grad.setColorAt(1, QColor(0, 5, 15, 220))
        painter.fillRect(0, 0, w, h, bg_grad)

        # Ligne lumineuse supérieure
        line_pen = QPen(QColor(0, 200, 255, 120))
        line_pen.setWidth(1)
        painter.setPen(line_pen)
        painter.drawLine(int(w * 0.05), 0, int(w * 0.95), 0)

        # ==================== BARRE DE SAISIE ====================
        input_bar_height = max(36, int(h * 0.10))
        input_margin_x = int(w * 0.08)
        input_y = 8
        input_rect = QRectF(input_margin_x, input_y,
                            w - 2 * input_margin_x, input_bar_height)

        # Fond de la barre
        bar_bg = QColor(0, 20, 40, 160)
        bar_path = QPainterPath()
        bar_path.addRoundedRect(input_rect, 6, 6)
        painter.fillPath(bar_path, bar_bg)

        # Bordure de la barre
        bar_border = QColor(0, 200, 255, int(80 + 30 * math.sin(self.glow_phase)))
        painter.setPen(QPen(bar_border, 1.5))
        painter.drawPath(bar_path)

        # Texte saisi
        text_font = QFont("Consolas", max(12, int(input_bar_height * 0.38)))
        painter.setFont(text_font)
        text_color = QColor(0, 230, 255, 230)
        painter.setPen(text_color)

        text_area = input_rect.adjusted(12, 0, -12, 0)
        display_text = self._input_text
        # Curseur clignotant
        if self._cursor_blink or (int(self.glow_phase * 5) % 2 == 0):
            display_text += "│"

        painter.drawText(text_area, Qt.AlignVCenter | Qt.AlignLeft, display_text)

        # Label de la barre (placeholder si vide)
        if not self._input_text:
            placeholder_color = QColor(0, 180, 220, 80)
            painter.setPen(placeholder_color)
            painter.drawText(text_area, Qt.AlignVCenter | Qt.AlignLeft, "Saisissez votre texte...")

        # ==================== CLAVIER ====================
        kb_top = input_y + input_bar_height + 8
        kb_margin_x = int(w * 0.06)
        kb_margin_bottom = int(h * 0.04)

        available_w = w - 2 * kb_margin_x
        available_h = h - kb_top - kb_margin_bottom

        rows_count = len(AZERTY_LAYOUT)
        key_gap = max(3, int(available_h * 0.025))
        row_height = (available_h - (rows_count - 1) * key_gap) / rows_count

        # Font pour les touches — proportionnel mais plafonné
        key_font_size = max(9, min(16, int(row_height * 0.35)))
        key_font = QFont("Consolas", key_font_size)
        key_font.setWeight(QFont.DemiBold)
        painter.setFont(key_font)

        # Pulsation subtile
        base_alpha = int(25 + 15 * math.sin(self.glow_phase))

        current_y = kb_top

        for row in AZERTY_LAYOUT:
            # Largeur totale en unités
            total_units = sum(span for _, span in row)
            gaps_total = (len(row) - 1) * key_gap
            unit_width = (available_w - gaps_total) / total_units

            # Centrer la rangée
            row_actual_w = total_units * unit_width + gaps_total
            current_x = kb_margin_x + (available_w - row_actual_w) / 2

            for label, span in row:
                key_w = span * unit_width + (span - 1) * key_gap * (1 if span > 1 else 0)
                # Pour les touches avec span > 1, on inclut les gaps internes
                if span > 1:
                    key_w = span * unit_width + max(0, int(span) - 1) * key_gap

                rect = QRectF(current_x, current_y, key_w, row_height)
                is_pressed = self._key_states.get(label, False)
                self._draw_key(painter, rect, label, is_pressed, base_alpha)
                current_x += key_w + key_gap

            current_y += row_height + key_gap

        # ==================== SCAN LINES (effet holographique) ====================
        scan_pen = QPen(QColor(0, 255, 255, 8))
        scan_pen.setWidth(1)
        painter.setPen(scan_pen)
        for sy in range(0, h, 3):
            painter.drawLine(0, sy, w, sy)

        painter.end()

    def _draw_key(self, painter: QPainter, rect: QRectF, text: str,
                  is_pressed: bool, base_alpha: int) -> None:
        """Dessine une touche holographique fine et élégante."""
        corner_radius = 4

        path = QPainterPath()
        path.addRoundedRect(rect, corner_radius, corner_radius)

        if is_pressed:
            # Surbrillance active — bleu lumineux
            bg_color = QColor(0, 120, 255, 140)
            text_color = QColor(220, 240, 255, 255)
            border_color = QColor(80, 200, 255, 255)
            border_width = 1.5
        else:
            # Repos — translucide discret
            bg_color = QColor(0, 40, 80, base_alpha)
            text_color = QColor(0, 210, 240, 180)
            border_color = QColor(0, 180, 220, int(50 + 20 * math.sin(self.glow_phase + rect.x() * 0.01)))
            border_width = 0.8

        # Dégradé vertical subtil pour le fond
        grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        grad.setColorAt(0, bg_color)
        darker = QColor(bg_color)
        darker.setAlpha(max(0, bg_color.alpha() - 15))
        grad.setColorAt(1, darker)

        painter.fillPath(path, grad)

        # Bordure fine
        pen = QPen(border_color, border_width)
        painter.setPen(pen)
        painter.drawPath(path)

        # Texte de la touche
        painter.setPen(text_color)

        # Labels spéciaux
        display = text
        if text == 'ESPACE':
            display = '―――――'
        elif text == 'ENTREE':
            display = '↵ Enter'
        elif text == 'BACK':
            display = '⌫'
        elif text == 'TAB':
            display = 'Tab →'
        elif text == 'CAPS':
            display = 'Caps'
        elif text == 'SHIFT':
            display = '⇧ Shift'

        painter.drawText(rect, Qt.AlignCenter, display)

        # Petit reflet sur le haut (highlight line) si non pressé
        if not is_pressed:
            highlight = QPen(QColor(0, 220, 255, 25), 0.5)
            painter.setPen(highlight)
            painter.drawLine(
                QPointF(rect.left() + corner_radius, rect.top() + 1),
                QPointF(rect.right() - corner_radius, rect.top() + 1)
            )
