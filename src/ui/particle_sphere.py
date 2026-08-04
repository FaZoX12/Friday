"""Particle Sphere 3D — Fluide numérique volumétrique J.A.R.V.I.S.

Sphère de particules 3D avec profondeur réelle, bruit procédural 3D,
opacité basée sur la profondeur et effet de glow additif.

REFONTE v5.0 — Rendu Volumétrique Complet :
- 25 000 particules distribuées en VOLUME (pas uniquement en surface).
- Bruit 3D procédural (Simplex-like) dans le Vertex Shader pour un fluide organique.
- Opacité par profondeur : les particules arrière s'estompent → vrai volume.
- Blending additif pour un halo lumineux naturel.
- Point sprites avec taille perspective-correcte.
"""

import math
import logging
import time

import numpy as np

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QWidget, QSizePolicy
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtGui import QMatrix4x4, QVector3D

try:
    from OpenGL.GL import *
    from OpenGL.GLU import *
    from OpenGL.GL.shaders import compileProgram, compileShader
    OPENGL_AVAILABLE = True
except ImportError:
    OPENGL_AVAILABLE = False
    logging.getLogger(__name__).warning("PyOpenGL non installé. pip install PyOpenGL.")

from . import hud_styles as S

logger = logging.getLogger(__name__)


# ========================== VERTEX SHADER ==========================
VERTEX_SHADER = """
#version 120

uniform float u_time;
uniform float u_audio;
uniform float u_baseRadius;
uniform float u_screenHeight;

attribute vec3 a_position;
attribute float a_phase;      // Phase aléatoire par particule
attribute float a_layer;      // 0.0 = surface, 1.0 = coeur

varying float v_depth;        // Profondeur normalisée pour le fragment
varying float v_intensity;    // Intensité lumineuse par particule
varying float v_layer;

// ---- Bruit procédural 3D (Simplex-like via combinaisons trig) ----
// Pas de texture-lookup, 100% arithmétique GPU.
vec3 hash3(vec3 p) {
    p = vec3(
        dot(p, vec3(127.1, 311.7, 74.7)),
        dot(p, vec3(269.5, 183.3, 246.1)),
        dot(p, vec3(113.5, 271.9, 124.6))
    );
    return fract(sin(p) * 43758.5453123) * 2.0 - 1.0;
}

float noise3D(vec3 p) {
    vec3 i = floor(p);
    vec3 f = fract(p);
    vec3 u = f * f * (3.0 - 2.0 * f);  // smoothstep

    return mix(
        mix(mix(dot(hash3(i + vec3(0,0,0)), f - vec3(0,0,0)),
                dot(hash3(i + vec3(1,0,0)), f - vec3(1,0,0)), u.x),
            mix(dot(hash3(i + vec3(0,1,0)), f - vec3(0,1,0)),
                dot(hash3(i + vec3(1,1,0)), f - vec3(1,1,0)), u.x), u.y),
        mix(mix(dot(hash3(i + vec3(0,0,1)), f - vec3(0,0,1)),
                dot(hash3(i + vec3(1,0,1)), f - vec3(1,0,1)), u.x),
            mix(dot(hash3(i + vec3(0,1,1)), f - vec3(0,1,1)),
                dot(hash3(i + vec3(1,1,1)), f - vec3(1,1,1)), u.x), u.y),
        u.z
    );
}

// FBM (Fractal Brownian Motion) — 3 octaves de bruit
float fbm(vec3 p) {
    float val = 0.0;
    float amp = 0.5;
    float freq = 1.0;
    for (int i = 0; i < 3; i++) {
        val += amp * noise3D(p * freq);
        freq *= 2.0;
        amp *= 0.5;
    }
    return val;
}

void main() {
    // Direction normalisée (vers l'extérieur de la sphère)
    vec3 dir = normalize(a_position);
    float origRadius = length(a_position);
    
    // ---- Déformation fluide chaotique via FBM 3D ----
    vec3 noiseInput = dir * 2.5 + vec3(u_time * 0.5, u_time * 0.4, -u_time * 0.3);
    float displacement = fbm(noiseInput + a_phase);
    
    // Les particules de surface subissent une énorme déformation (organique)
    float surfaceFactor = mix(0.05, 0.45, 1.0 - a_layer);
    
    // Respiration audio-réactive
    float audioPulse = u_audio * 0.5 * (1.0 + sin(a_phase * 6.28 + u_time * 4.0) * 0.5);
    
    // Position finale extrêmement déformée
    float finalRadius = origRadius * (1.0 + displacement * surfaceFactor + audioPulse);
    vec3 deformedPos = dir * finalRadius;
    
    // Courants fluides turbulents (latéral)
    float lateralNoise = noise3D(dir * 4.0 + vec3(u_time * 0.8));
    vec3 tangent = normalize(cross(dir, vec3(0.0, 1.0, 0.01)));
    vec3 bitangent = normalize(cross(dir, tangent));
    deformedPos += (tangent * lateralNoise + bitangent * noise3D(dir * 3.0 - u_time * 0.7)) 
                   * 0.15 * (1.0 + u_audio * 3.0);
    
    // MVP
    gl_Position = gl_ModelViewProjectionMatrix * vec4(deformedPos, 1.0);
    
    // ---- Profondeur dans l'espace caméra (pour opacité) ----
    vec4 viewPos = gl_ModelViewMatrix * vec4(deformedPos, 1.0);
    // Normaliser la profondeur Z entre [0, 1] (0 = le plus proche, 1 = le plus loin)
    // La caméra est à z=5, la sphère a un rayon ~1.5, donc les z vont de ~3.5 à ~6.5
    v_depth = clamp((-viewPos.z - 3.0) / 4.0, 0.0, 1.0);
    
    // ---- Taille des particules : petites et nombreuses ----
    float rnd = fract(sin(a_phase * 127.1) * 43758.5453);
    float baseSize = mix(1.0, 3.5, rnd);
    
    // Audio fait légèrement grossir
    float dynSize = baseSize * (1.0 + u_audio * 1.5);
    float perspSize = dynSize * (u_screenHeight * 0.4 / max(gl_Position.w, 0.1));
    gl_PointSize = clamp(perspSize, 1.0, 6.0);
    
    // ---- Intensité lumineuse ----
    // Les particules de surface brillent plus, celles du coeur sont plus ternes
    float noiseGlow = 0.5 + 0.5 * noise3D(dir * 2.0 + u_time * 0.2);
    v_intensity = mix(0.4, 1.0, noiseGlow) * mix(0.6, 1.0, 1.0 - a_layer);
    v_layer = a_layer;
}
"""

# ========================== FRAGMENT SHADER ==========================
FRAGMENT_SHADER = """
#version 120

uniform vec3 u_color;
uniform float u_audio;

varying float v_depth;
varying float v_intensity;
varying float v_layer;

void main() {
    // Distance depuis le centre du point sprite
    vec2 coord = gl_PointCoord - vec2(0.5);
    float dist = length(coord);
    
    // Discard hors du cercle — bord NET
    if (dist > 0.5) {
        discard;
    }
    
    // Cercle extrêmement net avec un micro-adoucissement anti-aliasing
    float edge = smoothstep(0.5, 0.45, dist);
    
    // Profondeur : les particules arrière sont plus transparentes
    float depthAlpha = mix(1.0, 0.15, v_depth);
    
    // Couleur cyan pure
    vec3 finalColor = u_color * v_intensity;
    
    // Alpha pour blending classique
    float alpha = edge * depthAlpha * (0.6 + v_intensity * 0.4);
    
    // Audio boost
    alpha *= (1.0 + u_audio * 0.5);
    finalColor *= (1.0 + u_audio * 0.3);
    
    // Clamp alpha pour éviter les dépassements
    alpha = clamp(alpha, 0.0, 1.0);
    
    gl_FragColor = vec4(finalColor, alpha);
}
"""


class ParticleSphere(QOpenGLWidget):
    """Sphère de fluide numérique 3D volumétrique avec Shaders GLSL."""

    def __init__(self, parent: QWidget = None) -> None:
        super().__init__(parent)
        
        # Correction du Bug de Disparition
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(100, 100)

        # Paramètres d'aération — beaucoup de particules, mais nettes et non-additives
        self.num_particles = 18000
        self.base_radius = 2.0
        
        # États d'animation
        self.rotation_x = 0.0
        self.rotation_y = 0.0
        self.audio_amplitude = 0.0
        self.status = "idle"
        self._last_frame_time = time.perf_counter()
        self._time_counter = 0.0
        
        # Couleur
        self._status_color = self._parse_hex_color(S.CYAN_NEON)
        
        # OpenGL
        self._shader = None
        self._vbo_pos = None
        self._vbo_phase = None
        self._vbo_layer = None
        
        # Timer de rendu (60 FPS)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._update_animation)
        self._timer.start(16)

    @staticmethod
    def _parse_hex_color(hex_color: str) -> tuple:
        h = hex_color.lstrip('#')
        return (int(h[0:2], 16) / 255.0,
                int(h[2:4], 16) / 255.0,
                int(h[4:6], 16) / 255.0)

    # ========================== GEOMETRY ==========================

    def _generate_particles(self):
        """Génère des particules distribuées en VOLUME (surface + intérieur).
        
        Retourne (positions, phases, layers) en float32.
        - positions: (N, 3)
        - phases: (N,) — phase aléatoire unique par particule
        - layers: (N,) — 0.0 = surface, 1.0 = coeur profond
        """
        n = self.num_particles
        R = self.base_radius
        
        # Distribution volumétrique : rayon aléatoire avec biais cubique 
        # vers la surface (r^(1/3) pour uniformité volumétrique)
        rng = np.random.default_rng(42)
        
        # 70% des particules concentrées sur la surface (rayon 0.85 à 1.0)
        # 30% dispersées à l'intérieur (rayon 0.0 à 0.85)
        n_surface = int(n * 0.7)
        n_interior = n - n_surface
        
        # --- Particules de surface (Distribution totalement chaotique) ---
        # L'aléatoire pur crée naturellement des amas/clusters organiques contrairement à Fibonacci
        u_surf = rng.random(n_surface).astype(np.float32)
        v_surf = rng.random(n_surface).astype(np.float32)
        theta_s = 2.0 * np.pi * u_surf
        phi_s = np.arccos(2.0 * v_surf - 1.0)
        
        surface_pos = np.empty((n_surface, 3), dtype=np.float32)
        radius_var = R * (0.90 + rng.random(n_surface) * 0.15).astype(np.float32)
        
        surface_pos[:, 0] = radius_var * np.sin(phi_s) * np.cos(theta_s)
        surface_pos[:, 1] = radius_var * np.cos(phi_s)
        surface_pos[:, 2] = radius_var * np.sin(phi_s) * np.sin(theta_s)
        
        surface_layers = rng.uniform(0.0, 0.2, size=n_surface).astype(np.float32)
        
        # --- Particules intérieures (distribution volumétrique) ---
        # Coordonnées sphériques aléatoires avec r^(1/3) pour uniformité
        u = rng.random(n_interior).astype(np.float32)
        v = rng.random(n_interior).astype(np.float32)
        radii = (rng.random(n_interior) ** (1.0/3.0) * R * 0.88).astype(np.float32)
        
        theta_i = 2.0 * np.pi * u
        phi_i = np.arccos(2.0 * v - 1.0)
        
        interior_pos = np.empty((n_interior, 3), dtype=np.float32)
        interior_pos[:, 0] = radii * np.sin(phi_i) * np.cos(theta_i)
        interior_pos[:, 1] = radii * np.cos(phi_i)
        interior_pos[:, 2] = radii * np.sin(phi_i) * np.sin(theta_i)
        
        interior_layers = (radii / (R * 0.88)).astype(np.float32)
        interior_layers = 1.0 - interior_layers  # Inverser: 1.0 = centre, 0.0 = proche surface
        
        # --- Assemblage ---
        positions = np.vstack([surface_pos, interior_pos]).astype(np.float32)
        phases = rng.uniform(0, 2 * math.pi, size=n).astype(np.float32)
        layers = np.concatenate([surface_layers, interior_layers]).astype(np.float32)
        
        return positions, phases, layers

    # ========================== OPENGL ==========================

    def initializeGL(self) -> None:
        if not OPENGL_AVAILABLE:
            return

        glClearColor(0.0, 0.0, 0.0, 1.0)
        # PAS de depth test pour les particules additives (pas d'occlusion géométrique)
        glDisable(GL_DEPTH_TEST)
        glEnable(GL_BLEND)
        # Blending CLASSIQUE (non additif). Cela permet aux particules de se superposer
        # sans jamais virer au blanc saturé. Le cyan reste purement cyan !
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        
        glEnable(GL_PROGRAM_POINT_SIZE)
        glEnable(GL_POINT_SPRITE)
        glEnable(GL_POINT_SMOOTH)
        glEnable(GL_MULTISAMPLE)
        glHint(GL_POINT_SMOOTH_HINT, GL_NICEST)
        # CRITIQUE: Active gl_PointCoord dans le fragment shader (compatibility profile)
        glTexEnvi(GL_POINT_SPRITE, GL_COORD_REPLACE, GL_TRUE)

        # Compilation des Shaders
        try:
            self._shader = compileProgram(
                compileShader(VERTEX_SHADER, GL_VERTEX_SHADER),
                compileShader(FRAGMENT_SHADER, GL_FRAGMENT_SHADER)
            )
            logger.info("ParticleSphere v5: Shaders GLSL compilés avec succès.")
        except Exception as e:
            logger.error(f"ParticleSphere v5: Erreur de compilation des shaders: {e}")
            self._shader = None
            return

        # Génération des données
        positions, phases, layers = self._generate_particles()
        
        # VBO Positions
        self._vbo_pos = glGenBuffers(1)
        glBindBuffer(GL_ARRAY_BUFFER, self._vbo_pos)
        glBufferData(GL_ARRAY_BUFFER, positions.nbytes, positions, GL_STATIC_DRAW)
        
        # VBO Phases
        self._vbo_phase = glGenBuffers(1)
        glBindBuffer(GL_ARRAY_BUFFER, self._vbo_phase)
        glBufferData(GL_ARRAY_BUFFER, phases.nbytes, phases, GL_STATIC_DRAW)
        
        # VBO Layers
        self._vbo_layer = glGenBuffers(1)
        glBindBuffer(GL_ARRAY_BUFFER, self._vbo_layer)
        glBufferData(GL_ARRAY_BUFFER, layers.nbytes, layers, GL_STATIC_DRAW)
        
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        
        logger.info(f"ParticleSphere v5: {self.num_particles} particules volumétriques (VBO x3).")

    def resizeGL(self, w: int, h: int) -> None:
        if not OPENGL_AVAILABLE:
            return
        # Utiliser les pixels PHYSIQUES pour le viewport (corrige le rendu 240p sur écrans HiDPI)
        dpr = self.devicePixelRatioF()
        pw = int(w * dpr)
        ph = int(h * dpr)
        glViewport(0, 0, pw, ph)
        glMatrixMode(GL_PROJECTION)
        glLoadIdentity()
        aspect = w / h if h != 0 else 1.0
        gluPerspective(45.0, aspect, 0.1, 50.0)
        glMatrixMode(GL_MODELVIEW)

    def paintGL(self) -> None:
        if not OPENGL_AVAILABLE or not self._shader:
            return

        glClear(GL_COLOR_BUFFER_BIT)

        glLoadIdentity()
        gluLookAt(0, 0, 7.0, 0, 0, 0, 0, 1, 0) # Recul de la caméra pour éviter le rognage par le viewport
        glRotatef(self.rotation_x, 1, 0, 0)
        glRotatef(self.rotation_y, 0, 1, 0)

        # Shader
        glUseProgram(self._shader)

        # Uniforms
        glUniform1f(glGetUniformLocation(self._shader, "u_time"), self._time_counter)
        glUniform1f(glGetUniformLocation(self._shader, "u_audio"), self.audio_amplitude)
        glUniform1f(glGetUniformLocation(self._shader, "u_baseRadius"), self.base_radius)
        glUniform1f(glGetUniformLocation(self._shader, "u_screenHeight"), float(self.height()))
        glUniform3f(glGetUniformLocation(self._shader, "u_color"), *self._status_color)

        # Attributs
        loc_pos = glGetAttribLocation(self._shader, "a_position")
        loc_phase = glGetAttribLocation(self._shader, "a_phase")
        loc_layer = glGetAttribLocation(self._shader, "a_layer")
        
        # Position
        glBindBuffer(GL_ARRAY_BUFFER, self._vbo_pos)
        glEnableVertexAttribArray(loc_pos)
        glVertexAttribPointer(loc_pos, 3, GL_FLOAT, GL_FALSE, 0, None)
        
        # Phase
        if loc_phase >= 0:
            glBindBuffer(GL_ARRAY_BUFFER, self._vbo_phase)
            glEnableVertexAttribArray(loc_phase)
            glVertexAttribPointer(loc_phase, 1, GL_FLOAT, GL_FALSE, 0, None)
        
        # Layer
        if loc_layer >= 0:
            glBindBuffer(GL_ARRAY_BUFFER, self._vbo_layer)
            glEnableVertexAttribArray(loc_layer)
            glVertexAttribPointer(loc_layer, 1, GL_FLOAT, GL_FALSE, 0, None)

        # DRAW
        glDrawArrays(GL_POINTS, 0, self.num_particles)

        # Nettoyage
        glDisableVertexAttribArray(loc_pos)
        if loc_phase >= 0:
            glDisableVertexAttribArray(loc_phase)
        if loc_layer >= 0:
            glDisableVertexAttribArray(loc_layer)
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        glUseProgram(0)

    # ========================== ANIMATION LOOP ==========================

    def _update_animation(self) -> None:
        now = time.perf_counter()
        dt = min(now - self._last_frame_time, 0.05)
        self._last_frame_time = now
        
        self._time_counter += dt

        speed_x, speed_y = 8.0, 15.0
        if self.status == "processing":
            speed_x, speed_y = 40.0, 80.0
        elif self.status == "speaking":
            speed_x, speed_y = 12.0, 25.0

        self.rotation_x = (self.rotation_x + speed_x * dt) % 360
        self.rotation_y = (self.rotation_y + speed_y * dt) % 360

        if OPENGL_AVAILABLE:
            self.update()
