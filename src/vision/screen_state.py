"""ScreenState Builder - Transforme une capture en données structurées."""

import logging
from typing import Any, Dict, List, Optional

import numpy as np

from ..agent.interfaces import ScreenState

logger = logging.getLogger(__name__)


class ScreenStateBuilder:
    """Construit un ScreenState à partir d'une capture.

    Fusionne les résultats de OCR, UI Automation et détection visuelle.
    """

    def __init__(self) -> None:
        self._ocr_engine: Optional[Any] = None
        self._ui_engine: Optional[Any] = None

    def build(self, image: np.ndarray, image_path: Optional[str] = None) -> ScreenState:
        """Construit un ScreenState complet.

        Args:
            image: Image numpy array (RGB).
            image_path: Chemin de l'image sauvegardée.

        Returns:
            ScreenState structuré.
        """
        import time

        height, width = image.shape[:2]

        state = ScreenState(
            timestamp=time.time(),
            resolution=(width, height),
            raw_image_path=image_path,
        )

        # OCR - extraire les textes
        try:
            texts = self._extract_texts(image)
            state.texts = texts
            state.buttons = self._detect_buttons(texts)
        except Exception as e:
            logger.warning(f"OCR indisponible: {e}")

        # Position souris
        try:
            import pyautogui
            x, y = pyautogui.position()
            state.mouse_position = {"x": x, "y": y}
        except Exception:
            pass

        # Fenêtre active
        try:
            import pyautogui
            window = pyautogui.getActiveWindow()
            if window:
                state.active_window = {
                    "title": window.title,
                    "left": window.left,
                    "top": window.top,
                    "width": window.width,
                    "height": window.height,
                }
        except Exception:
            pass

        return state

    def _extract_texts(self, image: np.ndarray) -> List[Dict[str, Any]]:
        """Extrait les textes visibles via OCR."""
        try:
            import pytesseract
            from PIL import Image

            pil_img = Image.fromarray(image)
            data = pytesseract.image_to_data(pil_img, output_type=pytesseract.Output.DICT)

            texts = []
            for i, text in enumerate(data["text"]):
                if text.strip() and int(data["conf"][i]) > 30:
                    texts.append({
                        "content": text,
                        "x": data["left"][i],
                        "y": data["top"][i],
                        "width": data["width"][i],
                        "height": data["height"][i],
                        "confidence": data["conf"][i],
                    })
            return texts
        except ImportError:
            logger.debug("pytesseract non installé, OCR désactivé")
            return []

    def _detect_buttons(self, texts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Détecte les boutons parmi les textes."""
        buttons = []
        button_keywords = ["ok", "cancel", "submit", "connexion", "login", 
                          "valider", "annuler", "suivant", "précédent",
                          "oui", "non", "fermer", "ouvrir", "enregistrer"]

        for text_info in texts:
            content = text_info["content"].lower().strip()
            if content in button_keywords or len(content) < 20:
                buttons.append({
                    "text": text_info["content"],
                    "x": text_info["x"],
                    "y": text_info["y"],
                    "width": text_info["width"],
                    "height": text_info["height"],
                })

        return buttons
