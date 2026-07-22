"""Capture d'écran et gestion multi-moniteurs."""

import logging
from pathlib import Path
from typing import Optional

import mss
import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)


class ScreenCapture:
    """Capture d'écran via MSS.

    Responsabilité unique : capturer l'écran.
    Ne prend aucune décision.
    """

    def __init__(self, save_dir: Optional[Path] = None) -> None:
        self._save_dir = save_dir or Path("data/screenshots")
        self._save_dir.mkdir(parents=True, exist_ok=True)
        self._sct = mss.mss()

    def capture_full(self) -> np.ndarray:
        """Capture l'écran complet (moniteur principal).

        Returns:
            Image numpy array (RGB).
        """
        monitor = self._sct.monitors[1]  # 0 = all, 1 = primary
        screenshot = self._sct.grab(monitor)
        img = Image.frombytes("RGB", screenshot.size, screenshot.bgra, "raw", "BGRX")
        return np.array(img)

    def capture_region(self, x: int, y: int, width: int, height: int) -> np.ndarray:
        """Capture une région spécifique.

        Args:
            x, y: Coordonnées du coin supérieur gauche.
            width, height: Dimensions.

        Returns:
            Image numpy array (RGB).
        """
        monitor = {"left": x, "top": y, "width": width, "height": height}
        screenshot = self._sct.grab(monitor)
        img = Image.frombytes("RGB", screenshot.size, screenshot.bgra, "raw", "BGRX")
        return np.array(img)

    def save_capture(self, image: np.ndarray, filename: Optional[str] = None) -> Path:
        """Sauvegarde une capture sur disque.

        Args:
            image: Image numpy array.
            filename: Nom du fichier (optionnel).

        Returns:
            Chemin du fichier sauvegardé.
        """
        if filename is None:
            import time
            filename = f"capture_{int(time.time())}.png"

        path = self._save_dir / filename
        Image.fromarray(image).save(path)
        logger.debug(f"Capture sauvegardée: {path}")
        return path

    def get_monitors(self) -> list[dict]:
        """Retourne la liste des moniteurs disponibles."""
        return [
            {
                "left": m["left"],
                "top": m["top"],
                "width": m["width"],
                "height": m["height"],
            }
            for m in self._sct.monitors[1:]
        ]
