"""Text-to-Speech Engine - Edge-TTS.

Responsabilité unique : transformer le texte en audio.
L'audio est joué en arrière-plan sans interface externe.
"""

import asyncio
import logging
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class TTSEngine:
    """Moteur de synthèse vocale via Edge-TTS.

    Joue l'audio en arrière-plan avec pygame.mixer (sans interface).
    Supprime automatiquement le fichier temporaire après lecture.
    """

    def __init__(
        self,
        voice: str = "fr-FR-DeniseNeural",
        rate: str = "+0%",
        volume: str = "+0%",
    ) -> None:
        self._voice = voice
        self._rate = rate
        self._volume = volume
        self._available = False
        self._pygame_available = False
        self._is_speaking = False
        self._check_availability()

    @property
    def is_speaking(self) -> bool:
        """Retourne True si le TTS est en train de prononcer un texte."""
        return self._is_speaking

    def _check_availability(self) -> None:
        """Vérifie si edge-tts et pygame sont disponibles."""
        try:
            import edge_tts
            self._available = True
            logger.info("Edge-TTS disponible")
        except ImportError:
            logger.warning("edge-tts non installé. pip install edge-tts")
            self._available = False

        try:
            import pygame
            pygame.mixer.init(frequency=24000, size=-16, channels=2, buffer=512)
            self._pygame_available = True
            logger.info("Pygame mixer initialisé pour lecture audio")
        except ImportError:
            logger.warning("pygame non installé. pip install pygame")
            self._pygame_available = False
        except Exception as e:
            logger.warning(f"Pygame mixer erreur: {e}")
            self._pygame_available = False

    async def synthesize(self, text: str, output_path: Optional[str] = None) -> Optional[str]:
        """Synthétise un texte en audio.

        Args:
            text: Texte à synthétiser.
            output_path: Chemin de sortie (optionnel).

        Returns:
            Chemin du fichier audio ou None.
        """
        if not self._available:
            logger.error("Edge-TTS non disponible")
            return None

        try:
            import edge_tts

            if output_path is None:
                # Fichier temporaire qu'on supprimera nous-mêmes
                with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
                    output_path = tmp.name

            communicate = edge_tts.Communicate(text, self._voice, rate=self._rate, volume=self._volume)
            await communicate.save(output_path)

            logger.info(f"Audio synthétisé: {output_path}")
            return output_path

        except Exception as e:
            logger.error(f"Erreur synthèse vocale: {e}")
            return None

    def speak(self, text: str) -> None:
        """Prononce un texte.

        Joue l'audio en arrière-plan puis supprime le fichier.
        Gère le cas où on est déjà dans un event loop (thread daemon).
        """
        if not self._available:
            logger.warning(f"[TTS Fallback] {text}")
            return

        if not text or not text.strip():
            logger.warning("TTS appelé avec texte vide")
            return

        def _do_speak():
            """Thread worker qui gère l'async proprement."""
            audio_path = None
            try:
                # Détecter si on est déjà dans un event loop
                try:
                    loop = asyncio.get_running_loop()
                except RuntimeError:
                    loop = None

                if loop is None:
                    # Pas de loop en cours → asyncio.run OK
                    audio_path = asyncio.run(self.synthesize(text))
                else:
                    # Déjà dans un event loop (thread daemon) → créer un nouveau loop
                    new_loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(new_loop)
                    try:
                        audio_path = new_loop.run_until_complete(self.synthesize(text))
                    finally:
                        new_loop.close()

                if audio_path:
                    self._play_and_cleanup(audio_path)

            except Exception as e:
                logger.error(f"Erreur TTS: {e}")
                # Tentative de nettoyage si le fichier existe
                if audio_path and os.path.exists(audio_path):
                    try:
                        os.remove(audio_path)
                    except OSError:
                        pass

        threading.Thread(target=_do_speak, daemon=True).start()

    def _play_and_cleanup(self, path: str) -> None:
        """Joue le fichier audio en arrière-plan puis le supprime.

        Args:
            path: Chemin du fichier MP3.
        """
        if self._pygame_available:
            try:
                import pygame

                def play_thread():
                    try:
                        self._is_speaking = True
                        pygame.mixer.music.load(path)
                        pygame.mixer.music.play()

                        # Attendre la fin de la lecture
                        while pygame.mixer.music.get_busy():
                            time.sleep(0.1)

                        self._is_speaking = False

                        # Supprimer le fichier temporaire
                        try:
                            os.remove(path)
                            logger.debug(f"Fichier audio supprimé: {path}")
                        except OSError:
                            pass
                    except Exception as e:
                        logger.error(f"Erreur lecture pygame: {e}")
                        self._is_speaking = False
                        # Fallback: tenter suppression même en cas d'erreur
                        try:
                            os.remove(path)
                        except OSError:
                            pass

                threading.Thread(target=play_thread, daemon=True).start()
                return

            except Exception as e:
                logger.warning(f"Pygame lecture échouée: {e}")

        # Fallback si pygame indisponible — utiliser playsound
        try:
            from playsound import playsound

            def play_fallback():
                try:
                    self._is_speaking = True
                    playsound(path, block=True)
                finally:
                    self._is_speaking = False
                    try:
                        os.remove(path)
                    except OSError:
                        pass

            threading.Thread(target=play_fallback, daemon=True).start()

        except ImportError:
            logger.error("Aucun lecteur audio disponible. pip install pygame ou playsound")
            # Supprimer quand même le fichier
            try:
                os.remove(path)
            except OSError:
                pass

    def list_voices(self) -> list[dict]:
        """Liste les voix disponibles."""
        if not self._available:
            return []

        try:
            import asyncio
            import edge_tts

            voices = asyncio.run(edge_tts.list_voices())
            return [
                {
                    "name": v["ShortName"],
                    "gender": v["Gender"],
                    "locale": v["Locale"],
                }
                for v in voices
                if v["Locale"].startswith("fr")
            ]
        except Exception as e:
            logger.error(f"Erreur listage voix: {e}")
            return []
