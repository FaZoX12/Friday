"""Voice Manager - Coordonne STT et TTS avec VAD.

Responsabilité unique : coordonner reconnaissance et synthèse vocale.
L'enregistrement s'arrête quand l'utilisateur arrête de parler (VAD).

CORRECTION v3.0 — latence quasi-instantanée:
Le bug critique venait de `sd.sleep(int(timeout * 1000))` qui bloquait
le thread principal pendant ~32 secondes MÊME APRÈS que le callback audio
ait levé `sd.CallbackStop()`. `sd.sleep()` ne sait pas que le stream est
terminé — il attend bêtement l'expiration du timeout.

Le correctif remplace `sd.sleep()` par un `threading.Event` (`_stop_event`):
- Le callback audio signale `_stop_event.set()` juste avant de lever
  `sd.CallbackStop()`.
- La boucle principale fait `_stop_event.wait(timeout=0.05)` et sort
  IMMÉDIATEMENT quand l'event est signalé.
- Résultat: la transition "Silence détecté" → "Écoute terminée" passe
  de ~32s à < 100ms.

silence_timeout réduit à 0.8s (était 1.2s) pour une réactivité accrue.
max_duration réduit à 15s (était 30s) — plus raisonnable pour une commande
vocale courte.
"""

import logging
import threading
import time
from typing import Optional

import numpy as np

from .stt_engine import STTEngine, Transcript
from .tts_engine import TTSEngine

logger = logging.getLogger(__name__)


class VoiceManager:
    """Gestionnaire vocal complet avec VAD (Voice Activity Detection).

    L'enregistrement démarre quand l'utilisateur parle
    et s'arrête après un silence configurable (par défaut 0.8s).
    """

    def __init__(
        self,
        stt_engine: Optional[STTEngine] = None,
        tts_engine: Optional[TTSEngine] = None,
        silence_timeout: float = 0.4,
    ) -> None:
        self._stt = stt_engine
        self._tts = tts_engine or TTSEngine()
        self._recording = False
        self._sample_rate = 16000
        self._channels = 1

        # Paramètres VAD
        self._vad_frame_duration = 0.03  # 30ms par frame
        self._vad_threshold = 0.015  # Seuil d'amplitude (ajustable)
        self._silence_timeout = silence_timeout
        self._max_duration = 15.0  # Durée max de sécurité (15s)
        self._pre_buffer_seconds = 0.5  # Buffer avant détection voix

    def listen_once(self, duration: Optional[float] = None) -> Optional[Transcript]:
        """Écoute avec VAD et transcrit.

        L'enregistrement commence quand l'utilisateur parle
        et s'arrête après le silence configuré (ou 15s max).

        Args:
            duration: Ignoré (conservé pour compatibilité API).

        Returns:
            Transcript ou None.
        """
        if self._stt is None:
            logger.error("STT non configuré")
            return None

        try:
            # ========== CORRECTION V4: Bloquer l'écoute pendant que Friday parle ==========
            # Empêche le micro de capter la voix TTS et d'auto-interrompre l'agent.
            if self._tts:
                while self._tts.is_speaking:
                    import time
                    time.sleep(0.1)

            logger.info("🎤 En attente de la voix... (parle maintenant)")
            self._recording = True

            audio_data = self._record_with_vad()
            self._recording = False

            if audio_data is None or len(audio_data) == 0:
                logger.info("🎤 Aucune voix détectée")
                return None

            duration = len(audio_data) / self._sample_rate
            logger.info(f"🎤 Écoute terminée ({duration:.1f}s), transcription...")

            transcript = self._stt.transcribe(audio_data, self._sample_rate)
            
            # --- FILTRE ANTI-HALLUCINATIONS WHISPER ---
            if transcript and transcript.text:
                text_lower = transcript.text.lower().strip()
                
                # 1. Blacklist stricte
                blacklist = [
                    "sous-titrage société radio-canada", 
                    "sous-titres", 
                    "merci.", 
                    "amara.org"
                ]
                if any(b in text_lower for b in blacklist):
                    logger.info(f"🎤 Hallucination STT bloquée (blacklist) : '{transcript.text}'")
                    return None
                    
                # 2. Filtre de durée vs nombre de mots
                word_count = len(text_lower.split())
                if duration < 2.5 and word_count < 3:
                    logger.info(f"🎤 Hallucination STT bloquée (durée {duration:.1f}s, {word_count} mots) : '{transcript.text}'")
                    return None
            # ------------------------------------------

            return transcript

        except ImportError:
            logger.error("sounddevice non installé. pip install sounddevice")
            return None
        except Exception as e:
            logger.error(f"Erreur écoute: {e}")
            self._recording = False
            return None

    def _record_with_vad(self) -> Optional[np.ndarray]:
        """Enregistre l'audio avec détection d'activité vocale.

        CORRECTION v3.0: utilise un threading.Event au lieu de sd.sleep()
        pour une sortie quasi-instantanée dès que le silence est détecté.

        Returns:
            Audio numpy array ou None si pas de voix.
        """
        import sounddevice as sd

        audio_buffer = []
        pre_buffer = []
        is_speaking = False
        silence_start = None
        max_samples = int(self._max_duration * self._sample_rate)
        pre_buffer_samples = int(self._pre_buffer_seconds * self._sample_rate)
        block_size = int(self._sample_rate * self._vad_frame_duration)

        # ========== CORRECTION v3.0: Event pour sortie instantanée ==========
        stop_event = threading.Event()

        def callback(indata, frames, time_info, status):
            nonlocal is_speaking, silence_start

            if status:
                logger.debug(f"Status audio: {status}")

            block = indata[:, 0].copy()
            rms = np.sqrt(np.mean(block**2))

            pre_buffer.append(block)
            if len(pre_buffer) > pre_buffer_samples // block_size:
                pre_buffer.pop(0)

            if rms > self._vad_threshold:
                if not is_speaking:
                    logger.info("🎤 Voix détectée!")
                    is_speaking = True
                    for b in pre_buffer:
                        audio_buffer.append(b)
                    pre_buffer.clear()
                silence_start = None
                audio_buffer.append(block)

            elif is_speaking:
                audio_buffer.append(block)
                if silence_start is None:
                    silence_start = time.time()
                elif time.time() - silence_start > self._silence_timeout:
                    logger.info("🎤 Silence détecté, arrêt...")
                    stop_event.set()  # ← Signal instantané au thread principal
                    raise sd.CallbackStop()

            total_samples = sum(len(b) for b in audio_buffer)
            if total_samples >= max_samples:
                logger.warning("🎤 Durée max atteinte, arrêt forcé")
                stop_event.set()  # ← Signal instantané au thread principal
                raise sd.CallbackStop()

        try:
            with sd.InputStream(
                samplerate=self._sample_rate,
                channels=self._channels,
                dtype="float32",
                blocksize=block_size,
                callback=callback,
            ):
                # ========== CORRECTION v3.0: polling léger au lieu de sd.sleep() ==========
                # sd.sleep() bloquait pendant ~32s même après CallbackStop.
                # Maintenant on attend l'Event avec un timeout court en boucle.
                deadline = time.time() + self._max_duration + 2.0
                while not stop_event.is_set():
                    remaining = deadline - time.time()
                    if remaining <= 0:
                        break
                    # Attend au max 50ms avant de re-vérifier — sortie quasi-instantanée
                    stop_event.wait(timeout=min(0.05, remaining))

        except sd.CallbackStop:
            pass
        except Exception as e:
            logger.error(f"Erreur stream audio: {e}")

        if not audio_buffer:
            return None

        return np.concatenate(audio_buffer)

    def speak(self, text: str) -> None:
        """Prononce un texte.

        Args:
            text: Texte à prononcer.
        """
        logger.info(f"🔊 Friday dit: {text}")
        if self._tts:
            self._tts.speak(text)

    def is_recording(self) -> bool:
        """Vérifie si une écoute est en cours."""
        return self._recording

    def stop_recording(self) -> None:
        """Arrête l'écoute en cours."""
        self._recording = False
