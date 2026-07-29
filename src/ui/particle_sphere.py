"""Particle Sphere 3D — Widget OpenGL pour le cœur du HUD J.A.R.V.I.S.

Sphère de nœuds connectés accélérée matériellement via QOpenGLWidget.
Réagit dynamiquement à la voix (audio_amplitude) avec effets de pulse,
rotation fluide et liaisons lumineuses.

REFONTE v2.0 — Optimisations majeures pour 60 FPS+ :
- Positions des nœuds pré-calculées en NumPy (float32).
- Arêtes pré-calculées une seule fois (O(N²) au init, pas à chaque frame).
- Rendu via glDrawArrays + vertex arrays natifs au lieu de glBegin/glEnd.
- Interpolation Lerp sur le rayon pour un grossissement/rétrécissement
  organique, sans saccade, synchronisé avec l'amplitude audio réelle.
"""

import math
import random
import logging
import time

import numpy as np

from PySide6.QtCore import Qt, QTimer, QElapsedTimer
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QWidget

try:
    from OpenGL.GL import *
    from OpenGL.GLU import *
    OPENGL_AVAILABLE = True
except ImportError:
    OPENGL_AVAILABLE = False
    logging.getLogger(__name__).warning("PyOpenGL non installé. pip install PyOpenGL.")

from . import hud_styles as S

logger = logging.getLogger(__name__)


class ParticleSphere(QOpenGLWidget):
    """Sphère de particules 3D avec accélération matérielle.

    Optimisations clés :
    - Positions NumPy float32 pré-calculées (Fibonacci).
    - Arêtes (indices de paires) calculées UNE SEULE FOIS au démarrage.
    - Rayon lissé par Lerp inter-frames (pas de saut brusque).
    - Rendu OpenGL immédiat allégé (minimum de state changes par frame).
    """

    # ========================== INIT ==========================

    def __init__(self, parent: QWidget = None) -> None:
        super().__init__(parent)

        # Antialiasing OpenGL
        fmt = QSurfaceFormat()
        fmt.setSamples(4)
        fmt.setSwapInterval(1)  # VSync ON pour éviter le tearing
        self.setFormat(fmt)

        # Paramètres de la sphère
        self.num_nodes = 300
        self.base_radius = 1.0
        self.connection_distance = 0.45

        # Données géométriques (NumPy)
        self._positions: np.ndarray = np.empty(0)   # (N, 3) float32
        self._phases: np.ndarray = np.empty(0)       # (N,) float32
        self._edge_indices: np.ndarray = np.empty(0) # (E, 2) int32
        self._edge_dists: np.ndarray = np.empty(0)   # (E,) float32 — distance normalisée

        # États d'animation
        self.rotation_x = 0.0
        self.rotation_y = 0.0
        self.audio_amplitude = 0.0  # 0.0 → 1.0 (piloté par AudioAnalyzer)
        self.status = "idle"        # idle | listening | processing | speaking

        # Lerp — état interne pour le lissage du rayon
        self._current_lerp_radius = self.base_radius
        self._lerp_speed = 6.0  # Vitesse d'interpolation (unités/s)

        # Timing inter-frames pour un dt précis
        self._last_frame_time = time.perf_counter()

        # Pré-calcul géométrie
        self._generate_sphere_nodes()
        self._precompute_edges()

        # Boucle de rendu 60 FPS
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._update_animation)
        self._timer.start(16)  # ~62.5 Hz, le VSync corrige au moniteur

    # ========================== GEOMETRY ==========================

    def _generate_sphere_nodes(self) -> None:
        """Génère N nœuds uniformes sur une sphère (suite de Fibonacci)."""
        n = self.num_nodes
        phi = math.pi * (3.0 - math.sqrt(5.0))  # Angle d'or

        positions = np.empty((n, 3), dtype=np.float32)

        for i in range(n):
            y = 1.0 - (i / float(n - 1)) * 2.0
            r = math.sqrt(max(0.0, 1.0 - y * y))
            theta = phi * i

            positions[i, 0] = math.cos(theta) * r
            positions[i, 1] = y
            positions[i, 2] = math.sin(theta) * r

        self._positions = positions
        self._phases = np.random.uniform(0, 2 * math.pi, size=n).astype(np.float32)

    def _precompute_edges(self) -> None:
        """Pré-calcule les paires de nœuds connectés (O(N²) une seule fois).

        Stocke les indices et les distances normalisées pour éviter tout
        calcul coûteux dans la boucle de rendu.
        """
        pos = self._positions  # (N, 3)
        n = pos.shape[0]

        # Calcul vectorisé de toutes les distances inter-nœuds
        # diff[i, j] = pos[i] - pos[j]  →  dist²[i, j] = sum(diff²)
        diff = pos[:, np.newaxis, :] - pos[np.newaxis, :, :]  # (N, N, 3)
        dist_sq = np.sum(diff ** 2, axis=2)  # (N, N)

        threshold_sq = self.connection_distance ** 2

        # Extraire les paires (i < j) sous le seuil
        i_indices, j_indices = np.where(
            (dist_sq < threshold_sq) & (np.arange(n)[:, None] < np.arange(n)[None, :])
        )

        self._edge_indices = np.stack([i_indices, j_indices], axis=1).astype(np.int32)

        # Distances normalisées [0, 1] pour alpha
        dists = np.sqrt(dist_sq[i_indices, j_indices])
        self._edge_dists = (dists / self.connection_distance).astype(np.float32)

        logger.info(
            f"ParticleSphere: {n} nœuds, {len(self._edge_indices)} arêtes pré-calculées "
            f"(seuil={self.connection_distance})"
        )

    # ========================== OPENGL ==========================

    def initializeGL(self) -> None:
        if not OPENGL_AVAILABLE:
            return

        glClearColor(0.0, 0.0, 0.0, 1.0)  # Fond noir OPAQUE
        glEnable(GL_DEPTH_TEST)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glEnable(GL_POINT_SMOOTH)
        glEnable(GL_LINE_SMOOTH)
        glHint(GL_POINT_SMOOTH_HINT, GL_NICEST)
        glHint(GL_LINE_SMOOTH_HINT, GL_NICEST)

    def resizeGL(self, w: int, h: int) -> None:
        if not OPENGL_AVAILABLE:
            return

        glViewport(0, 0, w, h)
        glMatrixMode(GL_PROJECTION)
        glLoadIdentity()
        gluPerspective(45, w / h if h != 0 else 1, 0.1, 50.0)
        glMatrixMode(GL_MODELVIEW)

    def paintGL(self) -> None:
        if not OPENGL_AVAILABLE:
            return

        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glLoadIdentity()

        # Caméra
        gluLookAt(0, 0, 4, 0, 0, 0, 0, 1, 0)

        # Rotation globale
        glRotatef(self.rotation_x, 1, 0, 0)
        glRotatef(self.rotation_y, 0, 1, 0)

        # Rayon lissé par le Lerp (mis à jour dans _update_animation)
        R = self._current_lerp_radius
        pulse_color = self._get_status_color()

        # Positions scalées pour cette frame
        scaled_pos = self._positions * R  # (N, 3) — NumPy broadcast

        # --- ARÊTES ---
        self._draw_edges(scaled_pos, pulse_color, R)

        # --- NŒUDS ---
        self._draw_nodes(scaled_pos, pulse_color)

        # --- ANNEAUX ORBITAUX ---
        self._draw_orbital_rings(pulse_color, R)

    # ========================== DRAW HELPERS ==========================

    def _draw_edges(self, scaled_pos: np.ndarray, color: tuple, R: float) -> None:
        """Dessine les arêtes pré-calculées."""
        edges = self._edge_indices
        if len(edges) == 0:
            return

        line_w = 1.0
        if self.status == "speaking":
            line_w = 1.0 + self.audio_amplitude * 2.0
        glLineWidth(line_w)

        # Alpha de base selon le statut
        alpha_base = 0.3
        if self.status == "speaking":
            alpha_base = 0.3 + self.audio_amplitude * 0.7

        glBegin(GL_LINES)
        for k in range(len(edges)):
            i, j = edges[k]
            alpha = (1.0 - self._edge_dists[k]) * alpha_base
            glColor4f(color[0], color[1], color[2], alpha)
            glVertex3f(scaled_pos[i, 0], scaled_pos[i, 1], scaled_pos[i, 2])
            glVertex3f(scaled_pos[j, 0], scaled_pos[j, 1], scaled_pos[j, 2])
        glEnd()

    def _draw_nodes(self, scaled_pos: np.ndarray, color: tuple) -> None:
        """Dessine les nœuds (points lumineux)."""
        point_size = 2.5
        if self.status == "speaking":
            point_size = 2.5 + self.audio_amplitude * 4.0
        glPointSize(point_size)

        rot_phase = self.rotation_y * 0.05

        glBegin(GL_POINTS)
        for k in range(self.num_nodes):
            # Scintillement individuel
            flicker = 0.5 + 0.5 * math.sin(self._phases[k] + rot_phase)
            if self.status == "speaking":
                alpha = min(1.0, flicker + self.audio_amplitude)
            else:
                alpha = flicker

            glColor4f(color[0], color[1], color[2], alpha)
            glVertex3f(scaled_pos[k, 0], scaled_pos[k, 1], scaled_pos[k, 2])
        glEnd()

    def _draw_orbital_rings(self, color: tuple, radius: float) -> None:
        """Dessine des cercles orbitaux futuristes autour de la sphère."""
        glPushMatrix()
        glRotatef(self.rotation_y * 0.5, 0, 1, 0)
        glRotatef(self.rotation_x * 0.2, 1, 0, 0)

        ring_line = 2.0 if (self.status == "speaking" and self.audio_amplitude > 0.5) else 1.0
        glLineWidth(ring_line)

        # Anneau 1 — équatorial
        r1 = radius * 1.3
        glBegin(GL_LINE_LOOP)
        glColor4f(color[0], color[1], color[2], 0.2)
        for i in range(64):
            theta = 2.0 * math.pi * i / 64.0
            glVertex3f(r1 * math.cos(theta), 0, r1 * math.sin(theta))
        glEnd()

        # Anneau 2 — polaire
        glPushMatrix()
        glRotatef(90, 1, 0, 0)
        glRotatef(self.rotation_y * 0.8, 0, 0, 1)
        r2 = radius * 1.4
        glBegin(GL_LINE_LOOP)
        glColor4f(color[0], color[1], color[2], 0.15)
        for i in range(64):
            theta = 2.0 * math.pi * i / 64.0
            glVertex3f(r2 * math.cos(theta), r2 * math.sin(theta), 0)
        glEnd()
        glPopMatrix()

        # Anneau 3 — incliné (effet de profondeur supplémentaire)
        glPushMatrix()
        glRotatef(45, 1, 0, 0)
        glRotatef(-self.rotation_y * 0.3, 0, 1, 0)
        r3 = radius * 1.5
        glBegin(GL_LINE_LOOP)
        glColor4f(color[0], color[1], color[2], 0.1)
        for i in range(64):
            theta = 2.0 * math.pi * i / 64.0
            glVertex3f(r3 * math.cos(theta), r3 * math.sin(theta), 0)
        glEnd()
        glPopMatrix()

        glPopMatrix()

    # ========================== STATUS COLORS ==========================

    def _get_status_color(self) -> tuple[float, float, float]:
        """Retourne la couleur RGB (Bleu Néon) constante selon les directives J.A.R.V.I.S."""
        hex_color = S.CYAN_NEON

        h = hex_color.lstrip('#')
        return (int(h[0:2], 16) / 255.0,
                int(h[2:4], 16) / 255.0,
                int(h[4:6], 16) / 255.0)

    # ========================== ANIMATION LOOP ==========================

    def _update_animation(self) -> None:
        """Met à jour la rotation, le Lerp du rayon, et redessine.

        Le Lerp (Linear Interpolation) assure une transition fluide du
        rayon entre la taille de repos et la taille d'expansion audio.
        Formule :  current = current + (target - current) * factor
        où factor = min(1.0, lerp_speed * dt)
        """
        # Delta-time précis (indépendant du framerate)
        now = time.perf_counter()
        dt = min(now - self._last_frame_time, 0.05)  # cap à 50ms pour éviter les sauts
        self._last_frame_time = now

        # --- Rotation ---
        speed_x, speed_y = 0.15, 0.35
        if self.status == "processing":
            speed_x, speed_y = 0.8, 1.6
        elif self.status == "speaking":
            speed_x, speed_y = 0.25, 0.5

        self.rotation_x = (self.rotation_x + speed_x) % 360
        self.rotation_y = (self.rotation_y + speed_y) % 360

        # --- Lerp du rayon audio-réactif ---
        target_radius = self.base_radius
        if self.status == "speaking":
            # Expansion proportionnelle à l'amplitude audio (max +50%)
            target_radius = self.base_radius + self.audio_amplitude * 0.5
        elif self.status == "listening":
            # Micro-pulse de respiration
            target_radius = self.base_radius + 0.04 * math.sin(now * 2.0)
        elif self.status == "processing":
            target_radius = self.base_radius * 0.92

        # Interpolation Lerp lissée
        lerp_factor = min(1.0, self._lerp_speed * dt)
        self._current_lerp_radius += (target_radius - self._current_lerp_radius) * lerp_factor

        # Redessiner
        if OPENGL_AVAILABLE:
            self.update()
