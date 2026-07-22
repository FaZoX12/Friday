"""Speech-to-Text Engine - Faster-Whisper."""

import io
import logging
import tempfile
from dataclasses import dataclass
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class Transcript:
    """Résultat de transcription."""
    text: str
    language: str = ""
    confidence: float = 0.0


class STTEngine:
    """Moteur de reconnaissance vocale via Faster-Whisper.

    Responsabilité unique : transformer l'audio en texte.
    """

    def __init__(
        self,
        model_size: str = "base",
        device: str = "cpu",
        compute_type: str = "int8",
        language: str = "fr",
    ) -> None:
        self._model_size = model_size
        self._device = device
        self._compute_type = compute_type
        self._language = language
        self._model: Optional[Any] = None
        self._load_model()

    def _load_model(self) -> None:
        """Charge le modèle Whisper."""
        try:
            from faster_whisper import WhisperModel
            logger.info(f"Chargement modèle Whisper: {self._model_size}")
            self._model = WhisperModel(
                self._model_size,
                device=self._device,
                compute_type=self._compute_type,
            )
            logger.info("Modèle Whisper chargé avec succès")
        except ImportError:
            logger.error("faster-whisper non installé. pip install faster-whisper")
            self._model = None
        except Exception as e:
            logger.error(f"Erreur chargement Whisper: {e}")
            self._model = None

    def transcribe(self, audio_data: np.ndarray, sample_rate: int = 16000) -> Optional[Transcript]:
        """Transcrit un audio en texte.

        Args:
            audio_data: Audio numpy array (float32).
            sample_rate: Taux d'échantillonnage.

        Returns:
            Transcript ou None en cas d'erreur.
        """
        if self._model is None:
            logger.error("Modèle Whisper non chargé")
            return None

        try:
            # Sauvegarder temporairement l'audio
            import soundfile as sf

            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                sf.write(tmp.name, audio_data, sample_rate)

                segments, info = self._model.transcribe(
                    tmp.name,
                    language=self._language,
                    beam_size=5,
                    vad_filter=True,
                )

                texts = []
                for segment in segments:
                    texts.append(segment.text)

                full_text = " ".join(texts).strip()

                if full_text:
                    return Transcript(
                        text=full_text,
                        language=info.language,
                        confidence=info.language_probability,
                    )
                return None

        except Exception as e:
            logger.error(f"Erreur transcription: {e}")
            return None

    def transcribe_file(self, file_path: str) -> Optional[Transcript]:
        """Transcrit un fichier audio.

        Args:
            file_path: Chemin du fichier audio.

        Returns:
            Transcript ou None.
        """
        if self._model is None:
            return None

        try:
            segments, info = self._model.transcribe(
                file_path,
                language=self._language,
                beam_size=5,
                vad_filter=True,
            )

            texts = [seg.text for seg in segments]
            full_text = " ".join(texts).strip()

            if full_text:
                return Transcript(
                    text=full_text,
                    language=info.language,
                    confidence=info.language_probability,
                )
            return None

        except Exception as e:
            logger.error(f"Erreur transcription fichier: {e}")
            return None
