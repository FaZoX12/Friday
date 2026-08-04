"""HUD Window - Fenetre principale J.A.R.V.I.S. (PySide6).

ARCHITECTURE V8.0 - Corrections definitives
============================================
Corrections appliquees par rapport a la V7 :

1. PROTOTYPES CTYPES STRICTS :
   Toutes les fonctions Win32 (SetWindowLongW, GetWindowLongW, SetWindowPos,
   ShowWindow, GetWindowRect, etc.) ont des argtypes/restype explicites.
   La fonction _as_long() convertit les masques 32-bit unsigned (ex WS_POPUP
   = 0x80000000) en int C signe sans debordement.

2. PLUS JAMAIS WS_POPUP :
   On retire uniquement WS_CAPTION, WS_THICKFRAME, etc. On ne force plus
   WS_POPUP qui causait un debordement signe 32-bit silencieux sous Python
   3.14 avec ctypes, detruisant le style complet de la fenetre.

3. GEOMETRIE REELLE (GetWindowRect) :
   Le timer de sync lit desormais la position/taille REELLE de la fenetre
   externe via GetWindowRect et ne la repositionne que si elle a derive.
   Corrige le probleme de Discord qui se remet en plein ecran au focus.

4. WM_MOUSEACTIVATE -> MA_NOACTIVATE :
   Intercepte dans nativeEvent pour que cliquer sur le fond du HUD ne
   vole jamais le focus a l'application encapsulee.

5. Fenetre NORMALE borderless (identique a V7) :
   Qt.Window | FramelessWindowHint, couvrant screen().geometry().
"""

import ctypes
import logging
import math
from ctypes import wintypes
from typing import Any, Callable, Optional, Tuple

from PySide6.QtCore import (
    Qt, Signal, Slot, QTimer, QRect, QEvent,
    QPropertyAnimation, QEasingCurve, QPoint,
)
from PySide6.QtGui import QShortcut, QKeySequence, QPainter, QColor, QPen, QFont
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout, QMessageBox

from . import hud_styles as S
from .particle_sphere import ParticleSphere
from .audio_analyzer import AudioAnalyzer
from .jarvis_clock import JarvisClock
from .virtual_keyboard import VirtualKeyboard
from .telemetry_widget import TelemetryWidget

from ..core.status import StatusProvider

logger = logging.getLogger(__name__)


# ========================== CONSTANTES WIN32 ==========================
GWL_STYLE          = -16
GWL_EXSTYLE        = -20
GWLP_HWNDPARENT    = -8

SW_SHOW            = 5
SW_SHOWNOACTIVATE  = 4
SW_RESTORE         = 9

WS_POPUP           = 0x80000000
WS_CHILD           = 0x40000000
WS_VISIBLE         = 0x10000000
WS_CAPTION         = 0x00C00000
WS_THICKFRAME      = 0x00040000
WS_SYSMENU         = 0x00080000
WS_MINIMIZEBOX     = 0x00020000
WS_MAXIMIZEBOX     = 0x00010000
WS_CLIPSIBLINGS    = 0x04000000
WS_EX_APPWINDOW    = 0x00040000

SWP_NOSIZE         = 0x0001
SWP_NOMOVE         = 0x0002
SWP_NOZORDER       = 0x0004
SWP_NOACTIVATE     = 0x0010
SWP_FRAMECHANGED   = 0x0020
SWP_SHOWWINDOW     = 0x0040

WM_SYSCOMMAND      = 0x0112
WM_MOUSEACTIVATE   = 0x0021
SC_MINIMIZE        = 0xF020
MA_NOACTIVATE      = 3

DWMWA_TRANSITIONS_FORCEDISABLED = 3


# ========================== HELPERS WIN32 ==========================

def _as_long(val: int) -> int:
    """Convertit un masque 32-bit unsigned en C signed long.

    Python 3 represente les entiers en precision arbitraire. Quand on passe
    une valeur >= 0x80000000 a ctypes via SetWindowLongW (qui attend un
    c_long, i.e. un int32 SIGNE), ctypes leve OverflowError ou tronque
    silencieusement. Cette fonction effectue le wrapping explicite.
    """
    val = val & 0xFFFFFFFF
    if val >= 0x80000000:
        val -= 0x100000000
    return val


# --- Prototypes SetWindowLongPtr (64-bit safe pour GWLP_HWNDPARENT) ---
try:
    _SetWindowLongPtr = ctypes.windll.user32.SetWindowLongPtrW
    _GetWindowLongPtr = ctypes.windll.user32.GetWindowLongPtrW
except AttributeError:
    _SetWindowLongPtr = ctypes.windll.user32.SetWindowLongW
    _GetWindowLongPtr = ctypes.windll.user32.GetWindowLongW

_SetWindowLongPtr.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_longlong]
_SetWindowLongPtr.restype  = ctypes.c_longlong
_GetWindowLongPtr.argtypes = [wintypes.HWND, ctypes.c_int]
_GetWindowLongPtr.restype  = ctypes.c_longlong

# --- Prototypes stricts pour les fonctions 32-bit standard ---
_user32 = ctypes.windll.user32

_SetWindowLong = _user32.SetWindowLongW
_SetWindowLong.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
_SetWindowLong.restype  = ctypes.c_long

_GetWindowLong = _user32.GetWindowLongW
_GetWindowLong.argtypes = [wintypes.HWND, ctypes.c_int]
_GetWindowLong.restype  = ctypes.c_long

_SetWindowPos = _user32.SetWindowPos
_SetWindowPos.argtypes = [
    wintypes.HWND,   # hWnd
    wintypes.HWND,   # hWndInsertAfter
    ctypes.c_int,    # X
    ctypes.c_int,    # Y
    ctypes.c_int,    # cx
    ctypes.c_int,    # cy
    wintypes.UINT,   # uFlags
]
_SetWindowPos.restype = wintypes.BOOL

_ShowWindow = _user32.ShowWindow
_ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_ShowWindow.restype  = wintypes.BOOL

_IsWindow = _user32.IsWindow
_IsWindow.argtypes = [wintypes.HWND]
_IsWindow.restype  = wintypes.BOOL

_IsWindowVisible = _user32.IsWindowVisible
_IsWindowVisible.argtypes = [wintypes.HWND]
_IsWindowVisible.restype  = wintypes.BOOL

_IsIconic = _user32.IsIconic
_IsIconic.argtypes = [wintypes.HWND]
_IsIconic.restype  = wintypes.BOOL

_GetWindowRect = _user32.GetWindowRect
_GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_GetWindowRect.restype  = wintypes.BOOL

_GetClientRect = _user32.GetClientRect
_GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_GetClientRect.restype  = wintypes.BOOL

_ClientToScreen = _user32.ClientToScreen
_ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
_ClientToScreen.restype  = wintypes.BOOL

_GetWindowTextLengthW = _user32.GetWindowTextLengthW
_GetWindowTextLengthW.argtypes = [wintypes.HWND]
_GetWindowTextLengthW.restype  = ctypes.c_int

_GetWindowThreadProcessId = _user32.GetWindowThreadProcessId
_GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_GetWindowThreadProcessId.restype  = wintypes.DWORD

_EnumWindows = _user32.EnumWindows
_EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


# ============================================================
#  WIDGET CENTRAL : fond noir OPAQUE + bordures neon
# ============================================================
class _NeonCentralWidget(QWidget):
    """Fond noir opaque + bordures neon pulsantes."""

    def __init__(self, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.glow_phase = 0.0

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        painter.fillRect(self.rect(), QColor(S.BG_BLACK))

        current_alpha = int(50 + 40 * math.sin(self.glow_phase))
        color = QColor(S.CYAN_NEON)
        for i in range(1, 5):
            a = max(0, current_alpha - (i * 12))
            color.setAlpha(a)
            pen = QPen(color)
            pen.setWidth(2)
            painter.setPen(pen)
            painter.drawRect(self.rect().adjusted(i, i, -i, -i))

        painter.end()


# ============================================================
#  SANDBOX : fenetre externe TOP-LEVEL "owned" (JAMAIS child)
# ============================================================
class SandboxContainer(QWidget):
    """Conteneur stylise (bordures HUD bleues) pilotant la fenetre overlay.

    L'application externe (Discord/Electron) reste une fenetre TOP-LEVEL
    autonome. Elle est simplement :
      - "owned" par le HUD (GWLP_HWNDPARENT) -> z-order garanti ;
      - repositionnee/redimensionnee en surimpression du container Qt.

    DIFFERENCES V8 vs V7 :
      - Pas de WS_POPUP force (evite le debordement ctypes).
      - Geometrie comparee via GetWindowRect reel.
      - Prototypes ctypes stricts partout.
    """

    SYNC_INTERVAL_MS = 500
    INNER_MARGIN = 12

    def __init__(self, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._embedded_hwnd: Optional[int] = None
        self._watch_pid: Optional[int] = None
        self._original_style: Optional[int] = None
        self._original_exstyle: Optional[int] = None

        self.setStyleSheet("background: transparent;")
        self.setFocusPolicy(Qt.NoFocus)

        self._sync_timer = QTimer(self)
        self._sync_timer.timeout.connect(self._sync_hwnd_geometry)
        self._sync_timer.start(self.SYNC_INTERVAL_MS)

    # ------------------------- PEINTURE -------------------------

    def paintEvent(self, event) -> None:
        """Dessine les bordures HUD bleues futuristes."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w, h = self.width(), self.height()
        margin = 8
        border_w = 3
        corner_len = 40

        neon = QColor(S.CYAN_NEON)

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(5, 10, 20, 230))
        painter.drawRect(margin, margin, w - 2 * margin, h - 2 * margin)

        pen = QPen(QColor(S.CYAN_BORDER))
        pen.setWidth(1)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(margin, margin, w - 2 * margin, h - 2 * margin)

        pen2 = QPen(neon)
        pen2.setWidth(border_w)
        pen2.setCapStyle(Qt.SquareCap)
        painter.setPen(pen2)
        painter.drawLine(margin, margin, margin + corner_len, margin)
        painter.drawLine(margin, margin, margin, margin + corner_len)
        painter.drawLine(w - margin - corner_len, margin, w - margin, margin)
        painter.drawLine(w - margin, margin, w - margin, margin + corner_len)
        painter.drawLine(margin, h - margin - corner_len, margin, h - margin)
        painter.drawLine(margin, h - margin, margin + corner_len, h - margin)
        painter.drawLine(w - margin - corner_len, h - margin, w - margin, h - margin)
        painter.drawLine(w - margin, h - margin - corner_len, w - margin, h - margin)

        pen3 = QPen(QColor(S.CYAN_NEON))
        pen3.setWidth(2)
        painter.setPen(pen3)
        mid_top_x1 = margin + corner_len + 20
        mid_top_x2 = w // 2 - 40
        painter.drawLine(mid_top_x1, margin, mid_top_x2, margin)
        painter.drawLine(mid_top_x1, margin - 8, mid_top_x1, margin + 8)
        painter.drawLine(mid_top_x2, margin - 4, mid_top_x2, margin + 4)

        painter.setPen(QColor(S.CYAN_NEON))
        font = QFont("Consolas", 8)
        font.setLetterSpacing(QFont.AbsoluteSpacing, 2)
        painter.setFont(font)
        label = "APP SANDBOX - FRIDAY OS"
        if self._embedded_hwnd:
            label = f"EMBEDDED HWND: {hex(self._embedded_hwnd)}"
        painter.drawText(margin + corner_len + 5, margin - 4, label)
        painter.end()

    # ------------------------- EMBED / RELEASE -------------------------

    def embed(self, hwnd: int) -> bool:
        """Ancre la fenetre Win32 `hwnd` en overlay owned (sans reparenting)."""
        try:
            if not _IsWindow(hwnd):
                logger.error(f"Sandbox: HWND {hwnd} invalide.")
                return False

            self.release()

            logger.info(f"Sandbox V8 (Overlay owned): ancrage de HWND {hwnd}")

            self._embedded_hwnd = hwnd
            self._watch_pid = self._pid_of(hwnd)
            self._original_style = _GetWindowLong(hwnd, GWL_STYLE)
            self._original_exstyle = _GetWindowLong(hwnd, GWL_EXSTYLE)

            if _IsIconic(hwnd):
                _ShowWindow(hwnd, SW_RESTORE)

            # 1. Styles : retirer les decorations SANS forcer WS_POPUP.
            #    On masque via _as_long() pour eviter le debordement 32-bit.
            strip_mask = WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX
            new_style = (self._original_style & ~strip_mask) | WS_VISIBLE | WS_CLIPSIBLINGS
            _SetWindowLong(hwnd, GWL_STYLE, _as_long(new_style))

            # Masquer de la barre des taches
            new_exstyle = self._original_exstyle & ~WS_EX_APPWINDOW
            _SetWindowLong(hwnd, GWL_EXSTYLE, _as_long(new_exstyle))

            # 2. Owner = HUD
            self._ensure_owner()

            # 3. Placement initial (FRAMECHANGED UNE SEULE fois)
            self._fit_hwnd_to_container(extra_flags=SWP_FRAMECHANGED | SWP_SHOWWINDOW)

            # 4. Affichage SANS activation
            _ShowWindow(hwnd, SW_SHOWNOACTIVATE)

            self.update()
            logger.info("Sandbox V8: application ancree avec succes (overlay owned).")
            return True

        except Exception as e:
            logger.error(f"Sandbox V8: exception durant embed(): {e}")
            self.release()
            return False

    def release(self) -> None:
        """Libere la fenetre encapsulee et restaure son etat autonome."""
        self._watch_pid = None
        hwnd = self._embedded_hwnd
        self._embedded_hwnd = None

        if hwnd is None:
            return

        logger.info(f"Sandbox: liberation de HWND {hwnd}")
        try:
            if _IsWindow(hwnd):
                # Detacher l'owner AVANT de restaurer les styles
                try:
                    _SetWindowLongPtr(hwnd, GWLP_HWNDPARENT, 0)
                except Exception:
                    pass
                if self._original_style is not None:
                    _SetWindowLong(hwnd, GWL_STYLE, _as_long(self._original_style))
                if self._original_exstyle is not None:
                    _SetWindowLong(hwnd, GWL_EXSTYLE, _as_long(self._original_exstyle))
                _SetWindowPos(
                    hwnd, 0, 0, 100, 800, 600,
                    SWP_FRAMECHANGED | SWP_NOZORDER | SWP_NOACTIVATE,
                )
                if _IsIconic(hwnd):
                    _ShowWindow(hwnd, SW_RESTORE)
        except Exception as e:
            logger.error(f"Sandbox: erreur release(): {e}")
        finally:
            self._original_style = None
            self._original_exstyle = None
            self.update()

    def cleanup(self) -> None:
        """Nettoyage complet avant destruction."""
        self._sync_timer.stop()
        self.release()

    # ------------------------- POSITIONNEMENT -------------------------

    def _client_origin_and_scale(self) -> Tuple[int, int, float]:
        """Retourne (origine_client_X, origine_client_Y, facteur Qt -> pixels)."""
        try:
            hud = self.window()
            hwnd = int(hud.winId())
            pt = wintypes.POINT(0, 0)
            _ClientToScreen(wintypes.HWND(hwnd), ctypes.byref(pt))
            rc = wintypes.RECT()
            _GetClientRect(wintypes.HWND(hwnd), ctypes.byref(rc))
            phys_w = max(1, rc.right - rc.left)
            qt_w = max(1, hud.width())
            return pt.x, pt.y, phys_w / qt_w
        except Exception:
            gp = self.window().mapToGlobal(QPoint(0, 0))
            return gp.x(), gp.y(), float(self.devicePixelRatioF())

    def _desired_rect(self) -> Tuple[int, int, int, int]:
        """Calcule le rectangle desire (gx, gy, gw, gh) en pixels ecran."""
        m = self.INNER_MARGIN
        pos_in_window = self.mapTo(self.window(), QPoint(0, 0))
        ox, oy, scale = self._client_origin_and_scale()

        gx = int(round(ox + (pos_in_window.x() + m) * scale))
        gy = int(round(oy + (pos_in_window.y() + m) * scale))
        gw = int(round(max(0, self.width() - 2 * m) * scale))
        gh = int(round(max(0, self.height() - 2 * m) * scale))
        return (gx, gy, gw, gh)

    def _actual_rect(self, hwnd: int) -> Tuple[int, int, int, int]:
        """Lit la position/taille REELLE de la fenetre via GetWindowRect."""
        rc = wintypes.RECT()
        _GetWindowRect(hwnd, ctypes.byref(rc))
        return (rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top)

    def _fit_hwnd_to_container(self, extra_flags: int = 0) -> None:
        """Aligne la fenetre native sur le container Qt."""
        hwnd = self._embedded_hwnd
        if not hwnd:
            return
        if not _IsWindow(hwnd):
            return

        desired = self._desired_rect()
        gx, gy, gw, gh = desired

        # Ne repositionner que si la fenetre a derive OU si extra_flags est set
        if not extra_flags:
            actual = self._actual_rect(hwnd)
            # Tolerance de 2px pour eviter le micro-jitter
            if (abs(actual[0] - gx) <= 2 and abs(actual[1] - gy) <= 2 and
                    abs(actual[2] - gw) <= 2 and abs(actual[3] - gh) <= 2):
                return

        _SetWindowPos(hwnd, 0, gx, gy, gw, gh,
                      SWP_NOZORDER | SWP_NOACTIVATE | extra_flags)

    def _ensure_owner(self) -> None:
        """Garantit que l'owner Win32 de la fenetre est bien le HWND du HUD."""
        if not self._embedded_hwnd:
            return
        try:
            hud_hwnd = int(self.window().winId())
            current = _GetWindowLongPtr(self._embedded_hwnd, GWLP_HWNDPARENT)
            if int(current or 0) != hud_hwnd:
                _SetWindowLongPtr(self._embedded_hwnd, GWLP_HWNDPARENT, hud_hwnd)
        except Exception as e:
            logger.debug(f"Sandbox: owner sync: {e}")

    def _sync_hwnd_geometry(self) -> None:
        """Filet de securite periodique (500 ms)."""
        # 1. HWND courant toujours valide ?
        if self._embedded_hwnd is not None and _IsWindow(self._embedded_hwnd):
            if _IsIconic(self._embedded_hwnd):
                logger.info("Sandbox: fenetre minimisee detectee -> restauration")
                _ShowWindow(self._embedded_hwnd, SW_RESTORE)
            self._ensure_owner()
            self._fit_hwnd_to_container()
            return

        # 2. HWND perdu : re-resolution par PID (splash screen Electron)
        if self._embedded_hwnd is not None:
            logger.warning("Sandbox: HWND encapsule detruit - re-resolution par PID...")
            self._embedded_hwnd = None
            self._original_style = None
            self._original_exstyle = None

        if self._watch_pid:
            new_hwnd = self._find_window_by_pid(self._watch_pid)
            if new_hwnd:
                logger.info(f"Sandbox: nouvelle fenetre detectee (HWND {new_hwnd}) -> re-encapsulation")
                self.embed(new_hwnd)

    # ------------------------- HELPERS WIN32 -------------------------

    @staticmethod
    def _pid_of(hwnd: int) -> int:
        pid = wintypes.DWORD()
        _GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    @staticmethod
    def _find_window_by_pid(pid: int) -> Optional[int]:
        """Retrouve la plus grande fenetre visible d'un PID donne."""
        best = {"hwnd": None, "area": 0}

        def _cb(h, lp):
            try:
                if _IsWindowVisible(h) and _GetWindowTextLengthW(h) > 0:
                    p = wintypes.DWORD()
                    _GetWindowThreadProcessId(h, ctypes.byref(p))
                    if p.value == pid:
                        r = wintypes.RECT()
                        _GetWindowRect(h, ctypes.byref(r))
                        area = max(0, r.right - r.left) * max(0, r.bottom - r.top)
                        if area > best["area"]:
                            best["area"] = area
                            best["hwnd"] = int(h)
            except Exception:
                pass
            return True

        _EnumWindows(_EnumWindowsProc(_cb), 0)
        return best["hwnd"]

    # ------------------------- EVENTS QT -------------------------

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_hwnd_to_container()

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        self._fit_hwnd_to_container()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._fit_hwnd_to_container)


# ============================================================
#  HUDWINDOW PRINCIPALE
# ============================================================
class HUDWindow(QMainWindow):
    """Fenêtre transparente HUD (PySide6) avec QOpenGLWidget."""

    _schedule_signal = Signal(object)
    text_submitted = Signal(str)

    def __init__(
        self,
        conversation: Any,
        status: StatusProvider,
        kill_switch: Callable[[], None],
        title: str = "Friday V2 - J.A.R.V.I.S. HUD",
        voice_manager: Any = None,
    ) -> None:
        self._app = QApplication.instance()
        if not self._app:
            import sys
            self._app = QApplication(sys.argv)

        super().__init__()
        self._app.setStyleSheet(S.GLOBAL_QSS)

        self._conversation = conversation
        self._status = status
        self._kill_switch = kill_switch
        self._title = title
        self._voice_manager = voice_manager

        self._audio_analyzer = AudioAnalyzer()
        if hasattr(self._voice_manager, "_tts"):
            self._audio_analyzer.set_tts_engine(self._voice_manager._tts)

        self.setWindowTitle(title)

        # ================================================================
        # FLAGS FENETRE
        # ================================================================
        # Fenetre NORMALE borderless : NI Qt.WindowFullScreen, NI
        # WindowStaysOnTopHint, NI Qt.Tool.
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)

        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.NoFocus)

        self._allow_minimize = False

        # Raccourci Echap
        self.shortcut_quit = QShortcut(QKeySequence("Escape"), self)
        self.shortcut_quit.setContext(Qt.ApplicationShortcut)
        self.shortcut_quit.activated.connect(self.stop)

        # Etat
        self._current_hud_pos = "center"
        self._anim: Optional[QPropertyAnimation] = None
        self._keyboard_anim: Optional[QPropertyAnimation] = None
        self._hud_scale_anim: Optional[QPropertyAnimation] = None
        self._sandbox: Optional[SandboxContainer] = None

        self._build_ui()

        # Timers
        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._update_status)
        self._status_timer.start(100)

        self._glow_timer = QTimer(self)
        self._glow_timer.timeout.connect(self._update_glow)
        self._glow_timer.start(50)

        self._current_state = "idle"
        self._schedule_signal.connect(self._execute_scheduled)
        
        # Connecter l'appui sur Entrée du clavier
        self.virtual_keyboard.enter_pressed.connect(self._on_keyboard_enter)

    # ========================== BUILD UI ==========================

    def _build_ui(self) -> None:
        """Assemble l'interface en positionnement absolu."""
        self._central = _NeonCentralWidget(self)
        self.setCentralWidget(self._central)

        self.hud_container = QWidget(self._central)
        self.hud_container.setGeometry(0, 0, 400, 520)
        self.hud_container.setStyleSheet("background: transparent;")

        hud_layout = QVBoxLayout(self.hud_container)
        hud_layout.setContentsMargins(0, 0, 0, 0)
        hud_layout.setSpacing(12)

        self.particle_sphere = ParticleSphere(self.hud_container)
        # On ne fixe PLUS la taille (ni minimum, ni maximum)
        # On supprime l'alignement pour que le QOpenGLWidget s'étende et remplisse tout l'espace alloué par le layout
        hud_layout.addWidget(self.particle_sphere, stretch=1)

        self.clock = JarvisClock(self.hud_container)
        hud_layout.addWidget(self.clock, alignment=Qt.AlignHCenter)
        
        # Tailles nominales (utilisées comme référence pour le scale)
        self._hud_nominal_w = 400
        self._hud_nominal_h = 520
        self._sphere_nominal = 400
        
        # Clavier Virtuel Holographique
        self.virtual_keyboard = VirtualKeyboard(self._central)
        self.virtual_keyboard.hide()
        self._keyboard_visible = False
        
        # Widget Télémétrie
        self.telemetry_widget = TelemetryWidget(self._central)
        self.telemetry_widget.hide()
        self._telemetry_visible = False

    # ========================== GEOMETRIE ==========================

    def _cover_entire_screen(self) -> None:
        """Couvre exactement la geometrie de l'ecran SANS passer en FullScreen."""
        screen = self._app.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.geometry())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)

        if self._sandbox is not None:
            self._sandbox.setGeometry(self._sandbox_rect())
            
        if self._keyboard_visible:
            self._update_keyboard_geometry(True)
            
        if self._telemetry_visible:
            pass

        if not hasattr(self, "_initial_centered"):
            self._initial_centered = True
            self.move_hud("center", duration=0)
        else:
            self.move_hud(self._current_hud_pos, duration=0)

    def _hud_target_rect(self, position: str) -> QRect:
        w = self._central.width()
        h = self._central.height()
        hw = self._hud_nominal_w
        hh = self._hud_nominal_h
        margin = 30

        if position == "center":
            return QRect((w - hw) // 2, (h - hh) // 2, hw, hh)
        elif position == "bottom-right":
            return QRect(w - hw - margin, h - hh - margin, hw, hh)
        elif position == "bottom-left":
            return QRect(margin, h - hh - margin, hw, hh)
        elif position == "top-right":
            return QRect(w - hw - margin, margin, hw, hh)
        elif position == "top-left":
            return QRect(margin, margin, hw, hh)
        return QRect((w - hw) // 2, (h - hh) // 2, hw, hh)

    def _sandbox_rect(self) -> QRect:
        """Zone centrale pour la sandbox."""
        w = self._central.width()
        h = self._central.height()

        pad_x = 40
        pad_y = 40
        hud_width = 400
        margin_from_hud = 30

        sandbox_w = w - pad_x - hud_width - margin_from_hud
        sandbox_h = h - pad_y - 80

        return QRect(pad_x, pad_y, sandbox_w, sandbox_h)

    def move_hud(self, position: str = "center", duration: int = 700) -> None:
        """Deplace le hud_container avec animation fluide."""
        if self._keyboard_visible:
            return  # On bloque les mouvements automatiques si le clavier est ouvert
            
        self._current_hud_pos = position
        target = self._hud_target_rect(position)

        if duration > 0:
            if self._anim is not None:
                self._anim.stop()
            self._anim = QPropertyAnimation(self.hud_container, b"geometry")
            self._anim.setDuration(duration)
            self._anim.setStartValue(self.hud_container.geometry())
            self._anim.setEndValue(target)
            self._anim.setEasingCurve(QEasingCurve.InOutCubic)
            self._anim.start()
        else:
            self.hud_container.setGeometry(target)

        self.hud_container.raise_()

    # ========================== GESTION DU CLAVIER ==========================
    
    @Slot()
    def show_keyboard(self) -> None:
        """Affiche le clavier virtuel et réduit la taille du HUD principal."""
        if self._keyboard_visible:
            return
            
        self._keyboard_visible = True
        self.virtual_keyboard.clear_text()
        self.virtual_keyboard.show()
        self.virtual_keyboard.raise_()
        
        w = self._central.width()
        h = self._central.height()
        
        # Clavier occupe les ~45% bas de l'écran
        kb_h = int(h * 0.45)
        kb_target = QRect(0, h - kb_h, w, kb_h)
        kb_start = QRect(0, h, w, kb_h)  # hors écran
        
        self.virtual_keyboard.setGeometry(kb_start)
        
        if self._keyboard_anim:
            self._keyboard_anim.stop()
        self._keyboard_anim = QPropertyAnimation(self.virtual_keyboard, b"geometry")
        self._keyboard_anim.setDuration(600)
        self._keyboard_anim.setStartValue(kb_start)
        self._keyboard_anim.setEndValue(kb_target)
        self._keyboard_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._keyboard_anim.start()
        
        # Animation du HUD : DÉPLACER sans REDIMENSIONNER (préserve les proportions de la sphère)
        hud_start = self.hud_container.geometry()
        
        # Zone disponible au-dessus du clavier
        available_top = h - kb_h - 20  # 20px de marge basse
        
        # Garder la taille nominale intacte — on ne fait que translater verticalement
        hud_target_w = self._hud_nominal_w
        hud_target_h = self._hud_nominal_h
        
        # Centrer horizontalement, placer en haut de la zone disponible
        hud_x = (w - hud_target_w) // 2
        hud_y = max(10, (available_top - hud_target_h) // 2)
        hud_target = QRect(hud_x, hud_y, hud_target_w, hud_target_h)
        
        if self._hud_scale_anim:
            self._hud_scale_anim.stop()
        self._hud_scale_anim = QPropertyAnimation(self.hud_container, b"geometry")
        self._hud_scale_anim.setDuration(600)
        self._hud_scale_anim.setStartValue(hud_start)
        self._hud_scale_anim.setEndValue(hud_target)
        self._hud_scale_anim.setEasingCurve(QEasingCurve.InOutCubic)
        self._hud_scale_anim.start()

    @Slot()
    def _on_keyboard_enter(self) -> None:
        """Appelé quand l'utilisateur valide le texte sur le clavier virtuel."""
        text = self.virtual_keyboard.get_text()
        if text:
            # On envoie le texte au système
            self.text_submitted.emit(text)
            self.virtual_keyboard.clear_text()
        self.hide_keyboard()

    def hide_keyboard(self) -> None:
        """Masque le clavier et restaure le HUD."""
        if not self._keyboard_visible:
            return
            
        self._keyboard_visible = False
        
        # CORRECTION: remettre le metadata à False pour ne pas re-déclencher show_keyboard
        try:
            self._status.set_metadata("keyboard_requested", False)
        except Exception:
            pass
        
        w = self._central.width()
        h = self._central.height()
        
        # Animation clavier vers le bas (hors écran)
        kb_start = self.virtual_keyboard.geometry()
        kb_target = QRect(0, h, w, kb_start.height())
        
        if self._keyboard_anim:
            self._keyboard_anim.stop()
        self._keyboard_anim = QPropertyAnimation(self.virtual_keyboard, b"geometry")
        self._keyboard_anim.setDuration(500)
        self._keyboard_anim.setStartValue(kb_start)
        self._keyboard_anim.setEndValue(kb_target)
        self._keyboard_anim.setEasingCurve(QEasingCurve.InCubic)
        self._keyboard_anim.finished.connect(self.virtual_keyboard.hide)
        self._keyboard_anim.start()
        
        # Le layout s'occupe de redimensionner la sphère automatiquement
        
        # Restauration du HUD à la position nominale
        hud_start = self.hud_container.geometry()
        hud_target = self._hud_target_rect(self._current_hud_pos)
        
        if self._hud_scale_anim:
            self._hud_scale_anim.stop()
        self._hud_scale_anim = QPropertyAnimation(self.hud_container, b"geometry")
        self._hud_scale_anim.setDuration(500)
        self._hud_scale_anim.setStartValue(hud_start)
        self._hud_scale_anim.setEndValue(hud_target)
        self._hud_scale_anim.setEasingCurve(QEasingCurve.InOutCubic)
        self._hud_scale_anim.start()

    def _update_keyboard_geometry(self, visible: bool) -> None:
        w = self._central.width()
        h = self._central.height()
        if visible:
            kb_h = int(h * 0.45)
            self.virtual_keyboard.setGeometry(0, h - kb_h, w, kb_h)

    # ========================== GARDES ANTI-DESTRUCTEURS ==========================

    def event(self, event) -> bool:
        t = event.type()
        if t == QEvent.Type.WindowDeactivate:
            logger.debug("WindowDeactivate - rendu maintenu")
        elif t == QEvent.Type.WindowActivate:
            logger.debug("WindowActivate")
        return super().event(event)

    def changeEvent(self, event) -> None:
        """Restaure immediatement le HUD si le shell tente de le minimiser."""
        if event.type() == QEvent.Type.WindowStateChange and not self._allow_minimize:
            if self.windowState() & Qt.WindowState.WindowMinimized:
                logger.info("Minimisation forcee interceptee -> restauration")
                QTimer.singleShot(0, self._restore_from_forced_minimize)
        super().changeEvent(event)

    def _restore_from_forced_minimize(self) -> None:
        if self.windowState() & Qt.WindowState.WindowMinimized:
            self.setWindowState(Qt.WindowState.WindowNoState)
        self._cover_entire_screen()
        self.show()

    def nativeEvent(self, eventType, message) -> Tuple[bool, int]:
        """Intercepte WM_SYSCOMMAND/SC_MINIMIZE et WM_MOUSEACTIVATE."""
        try:
            if eventType == b"windows_generic_MSG":
                msg = wintypes.MSG.from_address(int(message))

                # --- Bloquer la minimisation forcee ---
                if not self._allow_minimize:
                    if msg.message == WM_SYSCOMMAND and (msg.wParam & 0xFFF0) == SC_MINIMIZE:
                        logger.debug("SC_MINIMIZE intercepte - ignore (HUD persistant)")
                        return True, 0

                # --- Empecher le vol de focus au clic sur le fond du HUD ---
                if msg.message == WM_MOUSEACTIVATE:
                    # Retourner MA_NOACTIVATE (3) : le clic est transmis mais
                    # la fenetre n'est PAS activee -> Discord garde le focus.
                    return True, MA_NOACTIVATE
        except Exception:
            pass
        return super().nativeEvent(eventType, message)

    def _disable_dwm_transitions(self) -> None:
        """Desactive les animations DWM de la fenetre."""
        try:
            hwnd = int(self.winId())
            val = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(hwnd),
                DWMWA_TRANSITIONS_FORCEDISABLED,
                ctypes.byref(val),
                ctypes.sizeof(val),
            )
        except Exception as e:
            logger.debug(f"DWM transitions: {e}")

    # ========================== GLOW ==========================

    def _update_glow(self) -> None:
        self._central.glow_phase += 0.05
        self._central.update()

    # ========================== SANDBOX ==========================

    @Slot(int)
    def embed_external_app(self, hwnd: int) -> None:
        """Ancre une fenetre externe (overlay owned) - API appelee par SystemTool."""
        try:
            logger.info(f"Sandbox V8: integration overlay du HWND {hwnd}")

            self.release_external_app()

            self._sandbox = SandboxContainer(self._central)
            self._sandbox.setGeometry(self._sandbox_rect())
            self._sandbox.show()

            success = self._sandbox.embed(hwnd)
            if not success:
                logger.error("Sandbox V8: l'ancrage a echoue.")
                self._sandbox.hide()
                self._sandbox.deleteLater()
                self._sandbox = None
                return

            self.move_hud("bottom-right", duration=800)
            QTimer.singleShot(850, self.hud_container.raise_)

            logger.info("Sandbox V8: encapsulation reussie.")

        except Exception as e:
            logger.error(f"Sandbox V8: exception dans embed_external_app(): {e}")

    @Slot()
    def release_external_app(self) -> None:
        """Libere la fenetre encapsulee et recentre le Cercle."""
        if self._sandbox is not None:
            logger.info("Sandbox V8: liberation de l'application externe.")
            try:
                self._sandbox.cleanup()
                self._sandbox.hide()
                self._sandbox.setParent(None)
                self._sandbox.deleteLater()
            except Exception as e:
                logger.error(f"Sandbox V8: erreur release: {e}")
            finally:
                self._sandbox = None

        self.move_hud("center", duration=700)

    # ========================== STATUS ==========================

    def _update_status(self) -> None:
        try:
            status = self._status.status()

            new_state = "idle"
            if getattr(self._audio_analyzer, "_is_tts_active", lambda: False)():
                new_state = "speaking"
            elif status.is_listening:
                new_state = "listening"
            elif status.system_status == "processing":
                new_state = "processing"

            if new_state != self._current_state:
                self._current_state = new_state
                self.particle_sphere.status = new_state

            amp = self._audio_analyzer.update()
            self.particle_sphere.audio_amplitude = amp
            
            # Gestion du clavier virtuel via metadata
            kb_req = status.metadata.get("keyboard_requested")
            if kb_req is True and not self._keyboard_visible:
                self.show_keyboard()
            elif kb_req is False and self._keyboard_visible:
                self.hide_keyboard()
            
            # Gestion des commandes UI dynamiques (move_sphere)
            ui_cmds = status.metadata.get("ui_commands", [])
            if ui_cmds:
                for cmd in ui_cmds:
                    if cmd.get("action") == "move_sphere":
                        self.move_hud(cmd.get("position", "center"))
                # On efface les commandes traitées
                self._status.set_metadata("ui_commands", [])

            # Gestion de la télémétrie
            telemetry_data = status.metadata.get("telemetry_data")
            if telemetry_data:
                self.telemetry_widget.update_telemetry(telemetry_data)
                if not self._telemetry_visible:
                    self._telemetry_visible = True
                    self.telemetry_widget.show()
                    self._cover_entire_screen() # Repositionner
            elif self._telemetry_visible:
                self._telemetry_visible = False
                self.telemetry_widget.hide()
                if hasattr(self, "_telemetry_pos"):
                    delattr(self, "_telemetry_pos")

        except Exception as e:
            logger.debug(f"Erreur update status: {e}")

    # ========================== API COMPATIBILITE MAIN.PY ==========================

    @Slot(object)
    def _execute_scheduled(self, task: Callable[[], None]) -> None:
        try:
            task()
        except Exception as e:
            logger.error(f"Erreur tache planifiee: {e}")

    def _schedule(self, task: Callable[[], None]) -> None:
        self._schedule_signal.emit(task)

    def _append_history(self, sender: str, message: str) -> None:
        logger.info(f"[{sender}] {message}")

    def _append_log(self, message: str) -> None:
        logger.info(f"HUD: {message}")

    @property
    def _application(self):
        return self

    def after(self, ms: int, func: Callable) -> None:
        QTimer.singleShot(ms, func)

    # ========================== CYCLE DE VIE ==========================

    def run(self) -> None:
        logger.info("Demarrage HUD PySide6 V8.0 - Corrections definitives")
        screen = self._app.primaryScreen()
        if screen is not None:
            screen.geometryChanged.connect(lambda _g: self._cover_entire_screen())

        self._cover_entire_screen()
        self.show()
        self._disable_dwm_transitions()
        self._app.exec()

    @Slot()
    def stop(self) -> None:
        logger.info("Fermeture HUD")
        self.release_external_app()
        self.close()
        self._app.quit()

    def show_security_prompt(self, title: str, message: str) -> bool:
        """Boite de confirmation securisee."""
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle(title)
        msg_box.setText(message)
        msg_box.setIcon(QMessageBox.Warning)
        msg_box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        msg_box.setDefaultButton(QMessageBox.No)
        msg_box.setWindowFlags(Qt.Dialog | Qt.WindowStaysOnTopHint)
        msg_box.setStyleSheet(
            S.GLOBAL_QSS + f" QMessageBox {{ background-color: {S.BG_DARK}; border: 1px solid {S.CYAN_DIM}; }}"
        )
        return msg_box.exec() == QMessageBox.Yes
