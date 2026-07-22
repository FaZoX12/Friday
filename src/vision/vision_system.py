"""Vision System - Point d'entrée du système de vision."""

import logging
from typing import Optional

import numpy as np

from ..agent.interfaces import ScreenState, VisionProvider
from .capture import ScreenCapture
from .screen_state import ScreenStateBuilder

logger = logging.getLogger(__name__)


class VisionSystem(VisionProvider):
    """Système de vision complet.

    Responsabilité unique : transformer l'écran en ScreenState.
    Ne prend jamais de décision.
    """

    def __init__(self, capture: ScreenCapture, builder: ScreenStateBuilder) -> None:
        self._capture = capture
        self._builder = builder

    def capture_screen(self) -> ScreenState:
        """Capture l'écran et retourne un ScreenState.

        Returns:
            État structuré de l'écran.
        """
        logger.debug("Capture d'écran...")
        image = self._capture.capture_full()
        path = self._capture.save_capture(image)
        state = self._builder.build(image, str(path))
        logger.debug(f"ScreenState créé: {state.resolution}")
        return state

    def capture_region(self, x: int, y: int, width: int, height: int) -> ScreenState:
        """Capture une région spécifique.

        Args:
            x, y: Coordonnées.
            width, height: Dimensions.

        Returns:
            État structuré de la région.
        """
        image = self._capture.capture_region(x, y, width, height)
        return self._builder.build(image)
