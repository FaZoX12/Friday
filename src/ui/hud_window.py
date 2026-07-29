"""HUD Window - Fenetre principale J.A.R.V.I.S. (PySide6).

ARCHITECTURE V7.0 - "Borderless Fullscreen Window" + Sandbox Overlay Win32
==========================================================================
CORRECTIF DU BUG CRITIQUE (perte de rendu OpenGL + disparition de l'app
encapsulee au clic / touche Windows / Alt-Tab).

CHAINE CAUSALE DU BUG (V5/V6) :
1. run() appelait showFullScreen() avec les flags WindowStaysOnTopHint | Tool.
   Sous Windows, une fenetre Qt en etat FullScreen est geree comme une fenetre
   WS_POPUP topmost : des qu'elle perd l'activation (touche Windows, Alt-Tab,
   activation de Discord), le shell la MINIMISE.
2. Cette minimisation forcee :
   - detruit la surface native du QOpenGLWidget (resize 0x0 -> FBO detruit,
     contexte recree -> "le cercle saute / clignote / disparait") ;
   - CACHE AUTOMATIQUEMENT toute fenetre "owned" : Discord, liee au HUD via
     GWLP_HWNDPARENT, est masquee avec son owner -> "Discord disparait".
3. WA_TranslucentBackground sur le top-level forcait une layered window
   (WS_EX_LAYERED) dont la surface de composition DWM est invalidee a chaque
   bascule d'activation d'une app GPU (Chromium/Electron) -> flashs noirs.
4. Le timer de sync (100 ms) envoyait SWP_FRAMECHANGED en continu ->
   WM_NCCALCSIZE a 10 Hz sur la fenetre Chromium -> glitches.

SOLUTION V7 :
- Fenetre NORMALE (Qt.Window | FramelessWindowHint), NI fullscreen, NI topmost,
  NI Tool, couvrant exactement screen().geometry() : technique "Borderless
  Fullscreen Window" des moteurs de jeu modernes. Le DWM compose en continu,
  le swapchain OpenGL n'est JAMAIS suspendu, la perte de focus est inoffensive.
- Sandbox = fenetre externe TOP-LEVEL "owned" (GWLP_HWNDPARENT), jamais child :
  l'app Electron garde son message loop et sa surface GPU.
- Conversion DPI auto-calibree : GetClientRect (pixels physiques) / width() Qt
  -> correct quel que soit le mode High-DPI de Qt.
- Re-resolution automatique du HWND par PID (splash screen Electron).
- Gardes anti-minimisation (changeEvent + nativeEvent SC_MINIMIZE).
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
SC_MINIMIZE        = 0xF020

DWMWA_TRANSITIONS_FORCEDISABLED = 3

# ---- Helpers Win32 (prototypes ctypes definis UNE fois, restype 64-bit safe) ----
# SetWindowLongW est 32-bit : utiliser pour GWLP_HWNDPARENT TRONQUERAIT le
# handle 64-bit de l'owner (bug silencieux de la V6).
try:
    _SetWindowLongPtr = ctypes.windll.user32.SetWindowLongPtrW
    _GetWindowLongPtr = ctypes.windll.user32.GetWindowLongPtrW
except AttributeError:  # Python 32 bits (fallback)
    _SetWindowLongPtr = ctypes.windll.user32.SetWindowLongW
    _GetWindowLongPtr = ctypes.windll.user32.GetWindowLongW

_SetWindowLongPtr.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.HWND]
_GetWindowLongPtr.argtypes = [wintypes.HWND, ctypes.c_int]
_GetWindowLongPtr.restype  = wintypes.HWND  # evite la troncature 64-bit


def _u32():
    return ctypes.windll.user32


# ============================================================
#  WIDGET CENTRAL : fond noir OPAQUE + bordures neon
# ============================================================
class _NeonCentralWidget(QWidget):
    """Fond noir opaque + bordures neon pulsantes.

    Remplace WA_TranslucentBackground (qui forcait WS_EX_LAYERED et
    destabilisait la composition DWM du QOpenGLWidget a chaque perte de focus).
    NB : dans l'ancienne version, le paintEvent du QMainWindow etait de toute
    facon INVISIBLE (recouvert par le centralWidget opaque).
    """

    def __init__(self, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.glow_phase = 0.0

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # Fond noir OPAQUE (plus de layered window, on peint nous-memes)
        painter.fillRect(self.rect(), QColor(S.BG_BLACK))

        # Bordures neon pulsantes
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
    autonome : son message loop Chromium et sa surface GPU DirectComposition
    restent sous son controle exclusif. Elle est simplement :
      - "owned" par le HUD (GWLP_HWNDPARENT) -> z-order garanti au-dessus
        du HUD + suivi automatique minimisation/restauration ;
      - repositionnee/redimensionnee en surimpression du container Qt.
    """

    SYNC_INTERVAL_MS = 500   # filet de securite (le repositionnement est pilote par les events Qt)
    INNER_MARGIN = 12

    def __init__(self, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._embedded_hwnd: Optional[int] = None
        self._watch_pid: Optional[int] = None
        self._original_style: Optional[int] = None
        self._original_exstyle: Optional[int] = None
        self._last_rect: Optional[Tuple[int, int, int, int]] = None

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
        user32 = _u32()
        try:
            if not user32.IsWindow(hwnd):
                logger.error(f"Sandbox: HWND {hwnd} invalide.")
                return False

            self.release()

            logger.info(f"Sandbox V7 (Overlay owned): ancrage de HWND {hwnd}")

            self._embedded_hwnd = hwnd
            self._watch_pid = self._pid_of(hwnd)
            self._original_style = user32.GetWindowLongW(hwnd, GWL_STYLE)
            self._original_exstyle = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)

            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)

            # 1. Styles : fenetre POPUP autonome (top-level), sans caption.
            #    JAMAIS WS_CHILD / SetParent : Chromium garde son message loop
            #    et sa swapchain -> plus de conflit GPU au clic.
            new_style = (
                self._original_style
                & ~WS_CAPTION & ~WS_THICKFRAME & ~WS_SYSMENU
                & ~WS_MINIMIZEBOX & ~WS_MAXIMIZEBOX
            ) | WS_POPUP | WS_VISIBLE | WS_CLIPSIBLINGS
            user32.SetWindowLongW(hwnd, GWL_STYLE, new_style)

            # Masquee de la barre des taches (illusion d'integration).
            # Trade-off : elle disparait aussi d'Alt-Tab. Remettre
            # WS_EX_APPWINDOW si vous la voulez Alt-Tabbable.
            new_exstyle = self._original_exstyle & ~WS_EX_APPWINDOW
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_exstyle)

            # 2. Owner = HUD : z-order garanti au-dessus du HUD, et la fenetre
            #    suit automatiquement la minimisation/restauration de son owner.
            self._ensure_owner()

            # 3. Placement initial (FRAMECHANGED une SEULE fois, pour appliquer
            #    le changement de style - plus JAMAIS repete ensuite).
            self._last_rect = None
            self._fit_hwnd_to_container(extra_flags=SWP_FRAMECHANGED | SWP_SHOWWINDOW)

            # 4. Affichage SANS activation : ne vole jamais le focus.
            user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)

            self.update()
            logger.info("Sandbox V7: application ancree avec succes (overlay owned).")
            return True

        except Exception as e:
            logger.error(f"Sandbox V7: exception durant embed(): {e}")
            self.release()
            return False

    def release(self) -> None:
        """Libere la fenetre encapsulee et restaure son etat autonome."""
        self._watch_pid = None   # coupe aussi la re-resolution par PID
        hwnd = self._embedded_hwnd
        self._embedded_hwnd = None
        self._last_rect = None

        if hwnd is None:
            return

        logger.info(f"Sandbox: liberation de HWND {hwnd}")
        user32 = _u32()
        try:
            if user32.IsWindow(hwnd):
                # Detacher l'owner AVANT de restaurer les styles
                try:
                    _SetWindowLongPtr(hwnd, GWLP_HWNDPARENT, 0)
                except Exception:
                    pass
                if self._original_style is not None:
                    user32.SetWindowLongW(hwnd, GWL_STYLE, self._original_style)
                if self._original_exstyle is not None:
                    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, self._original_exstyle)
                user32.SetWindowPos(
                    hwnd, 0, 0, 100, 800, 600,
                    SWP_FRAMECHANGED | SWP_NOZORDER | SWP_NOACTIVATE,
                )
                if user32.IsIconic(hwnd):
                    user32.ShowWindow(hwnd, SW_RESTORE)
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
        """Retourne (origine_client_X, origine_client_Y, facteur Qt -> pixels).

        METHODE AUTO-CALIBREE (correctif du bug V6 "mapToGlobal / fenetre
        invisible") : on compare la zone cliente Win32 du HUD (PIXELS
        PHYSIQUES) avec sa largeur Qt (unites LOGIQUES). Le ratio est exact
        quel que soit le mode High-DPI de Qt6 (QT_ENABLE_HIGHDPI_SCALING=0
        ou 1), contrairement a devicePixelRatioF() dont la valeur depend
        du mode actif.
        """
        try:
            hud = self.window()
            hwnd = int(hud.winId())
            user32 = _u32()
            pt = wintypes.POINT(0, 0)
            user32.ClientToScreen(wintypes.HWND(hwnd), ctypes.byref(pt))
            rc = wintypes.RECT()
            user32.GetClientRect(wintypes.HWND(hwnd), ctypes.byref(rc))
            phys_w = max(1, rc.right - rc.left)
            qt_w = max(1, hud.width())
            return pt.x, pt.y, phys_w / qt_w
        except Exception:
            # Fallback : origine Qt globale + DPR natif (mode standard Qt6)
            gp = self.window().mapToGlobal(QPoint(0, 0))
            return gp.x(), gp.y(), float(self.devicePixelRatioF())

    def _fit_hwnd_to_container(self, extra_flags: int = 0) -> None:
        """Aligne la fenetre native sur le container Qt (coords ecran PHYSIQUES)."""
        hwnd = self._embedded_hwnd
        if not hwnd:
            return
        user32 = _u32()
        if not user32.IsWindow(hwnd):
            return

        m = self.INNER_MARGIN
        # Position du container dans la zone cliente Qt de la fenetre
        pos_in_window = self.mapTo(self.window(), QPoint(0, 0))
        ox, oy, scale = self._client_origin_and_scale()

        gx = int(round(ox + (pos_in_window.x() + m) * scale))
        gy = int(round(oy + (pos_in_window.y() + m) * scale))
        gw = int(round(max(0, self.width() - 2 * m) * scale))
        gh = int(round(max(0, self.height() - 2 * m) * scale))

        rect = (gx, gy, gw, gh)
        if rect == self._last_rect and not extra_flags:
            return  # rien n'a bouge -> aucun appel Win32, zero perturbation
        self._last_rect = rect

        # SWP_NOZORDER  : le z-order est deja garanti par la relation owner/owned.
        # SWP_NOACTIVATE: ne JAMAIS activer la fenetre depuis ici.
        # SWP_FRAMECHANGED n'est passe qu'a l'embed initial (jamais en sync
        # periodique : evite le spam WM_NCCALCSIZE sur Chromium).
        user32.SetWindowPos(hwnd, 0, gx, gy, gw, gh,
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
        """Filet de securite periodique (500 ms, sans FRAMECHANGED)."""
        user32 = _u32()

        # 1. HWND courant toujours valide ?
        if self._embedded_hwnd is not None and user32.IsWindow(self._embedded_hwnd):
            # Restauration anti-minimisation (Win+D, erreur shell...)
            if user32.IsIconic(self._embedded_hwnd):
                logger.info("Sandbox: fenetre minimisee detectee -> restauration")
                user32.ShowWindow(self._embedded_hwnd, SW_RESTORE)
            self._ensure_owner()
            self._fit_hwnd_to_container()
            return

        # 2. HWND perdu : les apps Electron (Discord) DETRUISENT et RECREENT
        #    leur fenetre principale apres le splash screen -> re-resolution par PID.
        if self._embedded_hwnd is not None:
            logger.warning("Sandbox: HWND encapsule detruit - re-resolution par PID...")
            self._embedded_hwnd = None
            self._original_style = None
            self._original_exstyle = None
            self._last_rect = None

        if self._watch_pid:
            new_hwnd = self._find_window_by_pid(self._watch_pid)
            if new_hwnd:
                logger.info(f"Sandbox: nouvelle fenetre detectee (HWND {new_hwnd}) -> re-encapsulation")
                self.embed(new_hwnd)

    # ------------------------- HELPERS WIN32 -------------------------

    @staticmethod
    def _pid_of(hwnd: int) -> int:
        pid = wintypes.DWORD()
        _u32().GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    @staticmethod
    def _find_window_by_pid(pid: int) -> Optional[int]:
        """Retrouve la plus grande fenetre visible avec titre d'un PID donne."""
        user32 = _u32()
        best = {"hwnd": None, "area": 0}
        EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def _cb(h, lp):
            try:
                if user32.IsWindowVisible(h) and user32.GetWindowTextLengthW(h) > 0:
                    p = wintypes.DWORD()
                    user32.GetWindowThreadProcessId(h, ctypes.byref(p))
                    if p.value == pid:
                        r = wintypes.RECT()
                        user32.GetWindowRect(h, ctypes.byref(r))
                        area = max(0, r.right - r.left) * max(0, r.bottom - r.top)
                        if area > best["area"]:
                            best["area"] = area
                            best["hwnd"] = int(h)
            except Exception:
                pass
            return True

        user32.EnumWindows(EnumProc(_cb), 0)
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
    """Fenetre graphique principale J.A.R.V.I.S. (PySide6) - V7.0."""

    _schedule_signal = Signal(object)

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
        # FLAGS FENETRE - POINT CRITIQUE DU CORRECTIF
        # ================================================================
        # Fenetre NORMALE borderless : NI Qt.WindowFullScreen, NI
        # WindowStaysOnTopHint, NI Qt.Tool.
        # -> Le shell Windows ne la minimise JAMAIS a la perte d'activation.
        # -> Le QOpenGLWidget n'est jamais detruit/redimensionne a 0x0.
        # -> Discord (owned) n'est jamais cachee avec un owner minimise.
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)

        # Le clic sur le fond du HUD ne vole pas le focus clavier a Discord.
        # (L'activation explicite reste possible via Alt-Tab -> raccourci Echap.)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

        # INTERDIT DESORMAIS : Qt.WA_TranslucentBackground sur le top-level
        # (forcait WS_EX_LAYERED -> invalidation DWM -> flashs noirs OpenGL).
        # Le fond noir est peint en opaque par _NeonCentralWidget.

        self.setFocusPolicy(Qt.NoFocus)

        # Autoriser (True) ou refuser (False) la minimisation du HUD
        # (Win+D / "Afficher le bureau"). False = HUD persistant.
        self._allow_minimize = False

        # Raccourci Echap (actif quand Friday est la fenetre active, ex. via Alt-Tab)
        self.shortcut_quit = QShortcut(QKeySequence("Escape"), self)
        self.shortcut_quit.setContext(Qt.ApplicationShortcut)
        self.shortcut_quit.activated.connect(self.stop)

        # Etat
        self._current_hud_pos = "center"
        self._anim: Optional[QPropertyAnimation] = None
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

    # ========================== BUILD UI ==========================

    def _build_ui(self) -> None:
        """Assemble l'interface en positionnement absolu."""
        self._central = _NeonCentralWidget(self)
        self.setCentralWidget(self._central)

        # HUD Container (Cercle + Horloge) - positionne en absolu
        self.hud_container = QWidget(self._central)
        self.hud_container.setFixedSize(400, 520)
        self.hud_container.setStyleSheet("background: transparent;")

        hud_layout = QVBoxLayout(self.hud_container)
        hud_layout.setContentsMargins(0, 0, 0, 0)
        hud_layout.setSpacing(12)

        self.particle_sphere = ParticleSphere(self.hud_container)
        self.particle_sphere.setFixedSize(400, 400)
        hud_layout.addWidget(self.particle_sphere)

        self.clock = JarvisClock(self.hud_container)
        hud_layout.addWidget(self.clock)

    # ========================== GEOMETRIE ==========================

    def _cover_entire_screen(self) -> None:
        """Couvre exactement la geometrie de l'ecran SANS passer en FullScreen.

        C'est LA correction cle : une fenetre normale borderless aux dimensions
        de l'ecran ne subit aucune transition d'etat a la perte de focus,
        contrairement a showFullScreen() (minimisee par le shell a la
        desactivation). screen.geometry() inclut la barre des taches ;
        utiliser availableGeometry() si vous voulez la laisser visible.
        """
        screen = self._app.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.geometry())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # NB : le QMainWindow redimensionne deja son centralWidget.

        if self._sandbox is not None:
            self._sandbox.setGeometry(self._sandbox_rect())

        if not hasattr(self, "_initial_centered"):
            self._initial_centered = True
            self.move_hud("center", duration=0)
        else:
            self.move_hud(self._current_hud_pos, duration=0)

    def _hud_target_rect(self, position: str) -> QRect:
        w = self._central.width()
        h = self._central.height()
        hw = self.hud_container.width()
        hh = self.hud_container.height()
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
        """Zone centrale pour la sandbox (laisse le HUD cercle en bas-droite)."""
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

    # ========================== GARDES ANTI-DESTRUCTEURS ==========================

    def event(self, event) -> bool:
        """Neutralisation explicite des evenements de desactivation.

        Avec une fenetre NORMALE (ni FullScreen ni topmost), WindowDeactivate
        n'a AUCUN effet destructeur dans Qt : le HWND n'est pas recree, le
        QOpenGLWidget n'est pas touche, les QTimer continuent de tourner et
        le DWM compose le swapchain en continu. On journalise simplement, et
        on s'interdit toute logique de masquage/repaint force ici.
        """
        t = event.type()
        if t == QEvent.Type.WindowDeactivate:
            logger.debug("WindowDeactivate - rendu maintenu, aucune action destructive")
        elif t == QEvent.Type.WindowActivate:
            logger.debug("WindowActivate")
        return super().event(event)

    def changeEvent(self, event) -> None:
        """Restaure immediatement le HUD si le shell tente de le minimiser."""
        if event.type() == QEvent.Type.WindowStateChange and not self._allow_minimize:
            if self.windowState() & Qt.WindowState.WindowMinimized:
                logger.info("Minimisation forcee par le shell interceptee -> restauration")
                QTimer.singleShot(0, self._restore_from_forced_minimize)
        super().changeEvent(event)

    def _restore_from_forced_minimize(self) -> None:
        if self.windowState() & Qt.WindowState.WindowMinimized:
            self.setWindowState(Qt.WindowState.WindowNoState)
        self._cover_entire_screen()
        self.show()

    def nativeEvent(self, eventType, message) -> Tuple[bool, int]:
        """Intercepte WM_SYSCOMMAND/SC_MINIMIZE avant meme que Qt ne le traduise."""
        try:
            if eventType == b"windows_generic_MSG" and not self._allow_minimize:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_SYSCOMMAND and (msg.wParam & 0xFFF0) == SC_MINIMIZE:
                    logger.debug("SC_MINIMIZE intercepte - ignore (HUD persistant)")
                    return True, 0
        except Exception:
            pass
        return super().nativeEvent(eventType, message)

    def _disable_dwm_transitions(self) -> None:
        """Desactive les animations DWM de la fenetre (restauration instantanee,
        aucun fondu susceptible de faire 'sauter' le contenu OpenGL)."""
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

    # ========================== SANDBOX - ENCAPSULATION WIN32 ==========================

    @Slot(int)
    def embed_external_app(self, hwnd: int) -> None:
        """Ancre une fenetre externe (overlay owned) - API appelee par SystemTool."""
        try:
            logger.info(f"Sandbox V7: integration overlay du HWND {hwnd}")

            self.release_external_app()

            self._sandbox = SandboxContainer(self._central)
            self._sandbox.setGeometry(self._sandbox_rect())
            self._sandbox.show()

            success = self._sandbox.embed(hwnd)
            if not success:
                logger.error("Sandbox V7: l'ancrage a echoue. L'app restera detachee.")
                self._sandbox.hide()
                self._sandbox.deleteLater()
                self._sandbox = None
                return

            # Animation: Cercle -> coin inferieur droit
            self.move_hud("bottom-right", duration=800)
            QTimer.singleShot(850, self.hud_container.raise_)

            logger.info("Sandbox V7: encapsulation reussie.")

        except Exception as e:
            logger.error(f"Sandbox V7: exception dans embed_external_app(): {e}")

    @Slot()
    def release_external_app(self) -> None:
        """Libere la fenetre encapsulee et recentre le Cercle."""
        if self._sandbox is not None:
            logger.info("Sandbox V7: liberation de l'application externe.")
            try:
                self._sandbox.cleanup()
                self._sandbox.hide()
                self._sandbox.setParent(None)
                self._sandbox.deleteLater()
            except Exception as e:
                logger.error(f"Sandbox V7: erreur release: {e}")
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
        logger.info("Demarrage HUD PySide6 V7.0 - Borderless Fullscreen Window + Sandbox Overlay")
        # Suivre un eventuel changement de resolution/ecran
        screen = self._app.primaryScreen()
        if screen is not None:
            screen.geometryChanged.connect(lambda _g: self._cover_entire_screen())

        # REMPLACE showFullScreen() : fenetre normale couvrant l'ecran.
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
        """Boite de confirmation securisee, parentee au HUD et toujours visible."""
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
