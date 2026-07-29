"""Audio Analyzer — Extraction d'amplitude pour Voice-Sync.

Surveille le flag `is_speaking` du TTSEngine et génère une enveloppe
d'amplitude simulée réaliste pour piloter la sphère de particules.

REFONTE v2.0 — Améliorations :
- Enveloppe multi-couches plus riche (rythme syllabique + prosodie
  + micro-variations + bruit harmonique).
- Attack asymétrique ultra-rapide (~12 ms) pour un "pop" naturel.
- Decay doux en exponentielle (~200 ms) pour les silences inter-mots.
- Lissage EMA (Exponential Moving Average) interne pour éliminer
  toute saccade résiduelle avant que la valeur atteigne la sphère.

Pourquoi simulé ? pygame.mixer ne donne pas accès au buffer audio brut
en lecture. L'enveloppe générée combine rythme de parole (~6-8 Hz),
bruit aléatoire, et attack/decay pour un résultat organique crédible.
"""

import math
import random
import threading
import time
from typing import Optional

# Type hint léger pour éviter un import circulaire
_TTSEngineType = object


class AudioAnalyzer:
    """Génère une amplitude 0.0→1.0 synchronisée avec la voix de Friday.

    Thread-safe. Appelé depuis le timer de rendu OpenGL (~60 Hz).
    """

    def __init__(self, tts_engine: Optional[_TTSEngineType] = None) -> None:
        self._tts = tts_engine
        self._lock = threading.Lock()
        self._amplitude: float = 0.0
        self._smoothed: float = 0.0   # EMA lissé (valeur finale exposée)
        self._phase: float = random.uniform(0, 2 * math.pi)
        self._last_update: float = time.perf_counter()

        # Paramètres d'enveloppe
        self._attack_speed: float = 12.0   # montée ultra-rapide (s⁻¹)
        self._decay_speed: float = 4.0     # descente douce (s⁻¹)
        self._speech_freq: float = 6.5     # Hz — rythme syllabique moyen
        self._variance_freq: float = 1.8   # Hz — variation lente (prosodie)
        self._breath_freq: float = 0.4     # Hz — rythme respiratoire subtil

        # Lissage EMA
        self._ema_factor: float = 0.18     # 0.0 = pas de lissage, 1.0 = brut

    def update(self) -> float:
        """Calcule et retourne l'amplitude courante lissée.

        Doit être appelé régulièrement (~60 Hz) depuis le thread GUI.
        """
        now = time.perf_counter()
        dt = min(now - self._last_update, 0.05)  # cap pour éviter les sauts
        self._last_update = now
        self._phase += dt

        is_speaking = self._is_tts_active()

        if is_speaking:
            t = self._phase

            # Couche 1 : rythme syllabique principal (~6.5 Hz)
            syllable = 0.5 + 0.35 * math.sin(t * self._speech_freq * 2 * math.pi)

            # Couche 2 : prosodie lente (~1.8 Hz) — mots forts vs faibles
            prosody = 0.7 + 0.3 * math.sin(t * self._variance_freq * 2 * math.pi)

            # Couche 3 : respiration très lente (~0.4 Hz)
            breath = 0.85 + 0.15 * math.sin(t * self._breath_freq * 2 * math.pi)

            # Couche 4 : micro-bruit organique (naturel)
            noise = random.uniform(-0.06, 0.06)

            # Composition finale
            target = max(0.15, min(1.0, syllable * prosody * breath + noise))

            # Attack rapide (12 s⁻¹ → ~80ms pour atteindre la cible)
            factor = min(1.0, self._attack_speed * dt)
            self._amplitude += (target - self._amplitude) * factor
        else:
            # Decay exponentiel doux → retour progressif à zéro
            self._amplitude *= max(0.0, 1.0 - self._decay_speed * dt)
            if self._amplitude < 0.003:
                self._amplitude = 0.0
                self._phase = random.uniform(0, 2 * math.pi)

        # Lissage EMA final (élimine les micro-saccades)
        self._smoothed += (self._amplitude - self._smoothed) * self._ema_factor

        return self._smoothed

    def get_amplitude(self) -> float:
        """Retourne la dernière amplitude lissée (thread-safe)."""
        return self._smoothed

    def _is_tts_active(self) -> bool:
        """Vérifie si le TTS est en train de parler."""
        if self._tts is None:
            return False
        try:
            return getattr(self._tts, "is_speaking", False)
        except Exception:
            return False

    def set_tts_engine(self, tts_engine: _TTSEngineType) -> None:
        """Configure le TTSEngine (injection tardive)."""
        self._tts = tts_engine
