"""Speech-to-Text Engine.

CORRECTION v2.3 — bug Windows "System error" à l'ouverture du .wav temporaire:
`tempfile.NamedTemporaryFile` garde un handle OUVERT sur le fichier pendant
tout le bloc `with`. Sous Windows, réécrire (soundfile) puis rouvrir
(`open(..., "rb")`) CE MÊME chemin pendant que ce handle est encore vivant
provoque un conflit de partage exclusif ("System error" lors de l'ouverture
par un autre processus/handle — ici le client HTTP Groq).

Le correctif applique le pattern Windows-safe standard:
1. `tempfile.mkstemp()` crée le fichier et retourne un descripteur bas niveau
   + un chemin.
2. On ferme IMMÉDIATEMENT ce descripteur (`os.close(fd)`) — plus aucun
   handle ouvert par nous à ce stade.
3. `soundfile.write()` ouvre, écrit, referme le fichier (son propre handle,
   qui se termine avant l'étape suivante).
4. `open(path, "rb")` pour l'upload, dans un `with` qui referme avant le
   `os.remove()` final (bloc `finally`).
À aucun moment deux handles ne coexistent sur le même chemin -> plus de
conflit Windows.

CORRECTION v2.3 — latence:
- `requests.Session()` réutilisée (Groq) au lieu d'une connexion TCP/TLS
  neuve à chaque appel.
- `beam_size` du repli local réduit à 1 (au lieu de 5): sur CPU, le repli
  local n'est là que pour le secours d'urgence — mieux vaut une réponse
  rapide qu'une précision maximale, Groq restant le chemin nominal précis.
"""

import logging
import os
import tempfile
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np

logger = logging.getLogger(__name__)

GROQ_TRANSCRIPTIONS_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_REQUEST_TIMEOUT = 15  # secondes — un clip vocal de quelques secondes doit répondre en <2s normalement


@dataclass
class Transcript:
    """Résultat de transcription."""
    text: str
    language: str = ""
    confidence: float = 0.0
    provider: str = ""  # "groq" ou "local", utile pour le debug/logs


def _write_audio_to_temp_wav(audio_data: np.ndarray, sample_rate: int) -> str:
    """Écrit l'audio dans un fichier .wav temporaire, de façon Windows-safe.

    Ne retourne le chemin qu'une fois le fichier totalement écrit ET fermé
    (aucun handle résiduel ouvert par cette fonction) — l'appelant est
    responsable de supprimer le fichier (os.remove) une fois fini.
    """
    import soundfile as sf

    fd, path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)  # ========== CORRECTION: fermer immédiatement, pas de handle qui traîne ==========
    sf.write(path, audio_data, sample_rate)  # soundfile ouvre/écrit/ferme lui-même
    return path


class _GroqWhisperBackend:
    """Backend cloud: Whisper Large v3 Turbo via l'API Groq (gratuite)."""

    def __init__(
        self,
        api_key: str,
        model: str = "whisper-large-v3-turbo",
        language: str = "fr",
        vocabulary_hint: str = "",
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._language = language
        self._vocabulary_hint = vocabulary_hint
        # ========== CORRECTION latence: session HTTP réutilisée (keep-alive) ==========
        import requests
        self._session = requests.Session()

    def transcribe(self, audio_data: np.ndarray, sample_rate: int) -> Optional[Transcript]:
        tmp_path = _write_audio_to_temp_wav(audio_data, sample_rate)

        try:
            data = {
                "model": self._model,
                "language": self._language,
                "response_format": "json",
                "temperature": 0.0,
            }
            if self._vocabulary_hint:
                data["prompt"] = self._vocabulary_hint

            headers = {"Authorization": f"Bearer {self._api_key}"}

            # Le fichier n'est ouvert QUE pour la durée de l'upload, dans son
            # propre bloc `with` — fermé avant le `finally` qui supprime le fichier.
            with open(tmp_path, "rb") as f:
                files = {"file": (os.path.basename(tmp_path), f, "audio/wav")}
                response = self._session.post(
                    GROQ_TRANSCRIPTIONS_URL,
                    headers=headers,
                    data=data,
                    files=files,
                    timeout=GROQ_REQUEST_TIMEOUT,
                )
        except Exception as e:
            logger.warning(f"Groq STT: erreur réseau ({e})")
            return None
        finally:
            try:
                os.remove(tmp_path)
            except OSError:
                pass  # best-effort, ne doit jamais faire échouer la transcription

        if response.status_code == 429:
            logger.warning("⚠️ Groq STT: quota atteint (429) — repli sur le moteur local")
            return None

        if response.status_code == 401:
            logger.error("❌ Groq STT: clé API invalide (401) — repli sur le moteur local")
            return None

        if response.status_code >= 400:
            logger.error(f"❌ Groq STT erreur {response.status_code}: {response.text[:200]}")
            return None

        payload = response.json()
        text = (payload.get("text") or "").strip()
        if not text:
            return None

        return Transcript(text=text, language=self._language, confidence=1.0, provider="groq")


class _LocalWhisperBackend:
    """Backend local de secours: faster-whisper (chargement paresseux)."""

    def __init__(
        self,
        model_size: str = "small",
        device: str = "cuda",
        compute_type: str = "float16",
        language: str = "fr",
        beam_size: int = 1,
    ) -> None:
        self._model_size = model_size
        self._device = device
        self._compute_type = compute_type
        self._language = language
        # ========== CORRECTION latence: beam_size réduit (secours = rapidité > précision max) ==========
        self._beam_size = beam_size
        self._model: Optional[Any] = None
        self._load_attempted = False

    def _ensure_loaded(self) -> None:
        if self._model is not None or self._load_attempted:
            return
        self._load_attempted = True
        try:
            from faster_whisper import WhisperModel
            logger.info(f"Chargement modèle Whisper local (secours): {self._model_size}")
            self._model = WhisperModel(
                self._model_size,
                device=self._device,
                compute_type=self._compute_type,
            )
            logger.info("Modèle Whisper local chargé avec succès")
        except ImportError:
            logger.error("faster-whisper non installé. pip install faster-whisper")
        except Exception as e:
            logger.error(f"Erreur chargement Whisper local: {e}")

    def transcribe(self, audio_data: np.ndarray, sample_rate: int) -> Optional[Transcript]:
        self._ensure_loaded()
        if self._model is None:
            logger.error("Modèle Whisper local non disponible — aucune transcription possible")
            return None

        tmp_path = _write_audio_to_temp_wav(audio_data, sample_rate)
        try:
            segments, info = self._model.transcribe(
                tmp_path,
                language=self._language,
                beam_size=self._beam_size,
                vad_filter=True,
            )
            full_text = " ".join(segment.text for segment in segments).strip()

            if full_text:
                return Transcript(
                    text=full_text,
                    language=info.language,
                    confidence=info.language_probability,
                    provider="local",
                )
            return None

        except Exception as e:
            logger.error(f"Erreur transcription locale: {e}")
            return None
        finally:
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    def transcribe_file(self, file_path: str) -> Optional[Transcript]:
        self._ensure_loaded()
        if self._model is None:
            return None
        try:
            segments, info = self._model.transcribe(
                file_path, language=self._language, beam_size=self._beam_size, vad_filter=True,
            )
            full_text = " ".join(seg.text for seg in segments).strip()
            if full_text:
                return Transcript(
                    text=full_text, language=info.language,
                    confidence=info.language_probability, provider="local",
                )
            return None
        except Exception as e:
            logger.error(f"Erreur transcription fichier (local): {e}")
            return None


class STTEngine:
    """Façade STT: Groq (cloud, primaire) avec repli automatique en local.

    Interface publique inchangée (transcribe / transcribe_file).
    """

    def __init__(
        self,
        model_size: str = "small",
        device: str = "cuda",
        compute_type: str = "float16",
        language: str = "fr",
        groq_api_key: str = "",
        groq_model: str = "whisper-large-v3-turbo",
        vocabulary_hint: str = "",
        stt_provider: str = "auto",
        local_beam_size: int = 1,
    ) -> None:
        logger.info(f"🚀 INFO: Moteur local Whisper configuré pour utiliser l'accélération GPU ({device}, {compute_type})")
        self._local = _LocalWhisperBackend(model_size, device, compute_type, language, local_beam_size)

        use_groq = bool(groq_api_key) and stt_provider in ("auto", "groq")
        self._groq: Optional[_GroqWhisperBackend] = (
            _GroqWhisperBackend(groq_api_key, groq_model, language, vocabulary_hint)
            if use_groq else None
        )

        if self._groq is not None:
            logger.info(f"🎙️ STT primaire: Groq ({groq_model}) — repli local si indisponible")
        else:
            reason = "clé API absente" if not groq_api_key else f"stt_provider='{stt_provider}'"
            logger.warning(f"🎙️ STT: mode local uniquement ({reason})")

    def transcribe(self, audio_data: np.ndarray, sample_rate: int = 16000) -> Optional[Transcript]:
        """Transcrit un audio en texte. Essaie Groq d'abord, puis local."""
        if self._groq is not None:
            try:
                result = self._groq.transcribe(audio_data, sample_rate)
                if result is not None:
                    return result
                logger.warning("Groq STT a échoué ou n'a rien renvoyé — repli local")
            except Exception as e:
                logger.warning(f"Groq STT indisponible ({e}) — repli local")

        return self._local.transcribe(audio_data, sample_rate)

    def transcribe_file(self, file_path: str) -> Optional[Transcript]:
        """Transcrit un fichier audio (utilisé hors pipeline micro temps réel)."""
        return self._local.transcribe_file(file_path)

    def list_voices(self) -> list:
        """Conservé pour compatibilité ascendante (n'est pas lié au STT)."""
        return []
