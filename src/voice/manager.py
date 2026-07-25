"""Voice Manager - Coordonne STT et TTS avec VAD.

Responsabilité unique : coordonner reconnaissance et synthèse vocale.
L'enregistrement s'arrête quand l'utilisateur arrête de parler (VAD).

CORRECTION v2.3 — latence: silence_timeout devient configurable (au lieu
d'être figé à 1.5s en dur), pour permettre de le réduire légèrement et
gagner en réactivité perçue.
"""

import logging
import queue
import threading
import time
from typing import Callable, Optional

import numpy as np

from .stt_engine import STTEngine, Transcript
from .tts_engine import TTSEngine

logger = logging.getLogger(__name__)


class VoiceManager:
    """Gestionnaire vocal complet avec VAD (Voice Activity Detection).

    L'enregistrement démarre quand l'utilisateur parle
    et s'arrête après un silence configurable (par défaut 1.2s).
    """

    def __init__(
        self,
        stt_engine: Optional[STTEngine] = None,
        tts_engine: Optional[TTSEngine] = None,
        silence_timeout: float = 1.2,
    ) -> None:
        self._stt = stt_engine
        self._tts = tts_engine or TTSEngine()
        self._recording = False
        self._sample_rate = 16000
        self._channels = 1

        # Paramètres VAD
        self._vad_frame_duration = 0.03  # 30ms par frame
        self._vad_threshold = 0.015  # Seuil d'amplitude (ajustable)
        # ========== CORRECTION v2.3: configurable (était figé à 1.5) ==========
        self._silence_timeout = silence_timeout
        self._max_duration = 30.0  # Durée max de sécurité (30s)
        self._pre_buffer_seconds = 0.5  # Buffer avant détection voix

    def listen_once(self, duration: Optional[float] = None) -> Optional[Transcript]:
        """Écoute avec VAD et transcrit.

        L'enregistrement commence quand l'utilisateur parle
        et s'arrête après le silence configuré (ou 30s max).

        Args:
            duration: Ignoré (conservé pour compatibilité API).

        Returns:
            Transcript ou None.
        """
        if self._stt is None:
            logger.error("STT non configuré")
            return None

        try:
            logger.info("🎤 En attente de la voix... (parle maintenant)")
            self._recording = True

            audio_data = self._record_with_vad()
            self._recording = False

            if audio_data is None or len(audio_data) == 0:
                logger.info("🎤 Aucune voix détectée")
                return None

            logger.info(f"🎤 Écoute terminée ({len(audio_data)/self._sample_rate:.1f}s), transcription...")

            return self._stt.transcribe(audio_data, self._sample_rate)

        except ImportError:
            logger.error("sounddevice non installé. pip install sounddevice")
            return None
        except Exception as e:
            logger.error(f"Erreur écoute: {e}")
            self._recording = False
            return None

    def _record_with_vad(self) -> Optional[np.ndarray]:
        """Enregistre l'audio avec détection d'activité vocale.

        Returns:
            Audio numpy array ou None si pas de voix.
        """
        import sounddevice as sd

        audio_buffer = []
        pre_buffer = []
        is_speaking = False
        silence_start = None
        start_time = time.time()
        max_samples = int(self._max_duration * self._sample_rate)
        pre_buffer_samples = int(self._pre_buffer_seconds * self._sample_rate)
        block_size = int(self._sample_rate * self._vad_frame_duration)
        stream_stopped = False

        def callback(indata, frames, time_info, status):
            nonlocal is_speaking, silence_start, stream_stopped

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
                    stream_stopped = True
                    raise sd.CallbackStop()

            total_samples = sum(len(b) for b in audio_buffer)
            if total_samples >= max_samples:
                logger.warning("🎤 Durée max atteinte, arrêt forcé")
                stream_stopped = True
                raise sd.CallbackStop()

        try:
            with sd.InputStream(
                samplerate=self._sample_rate,
                channels=self._channels,
                dtype="float32",
                blocksize=block_size,
                callback=callback,
            ):
                timeout = self._max_duration + 2.0
                sd.sleep(int(timeout * 1000))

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
