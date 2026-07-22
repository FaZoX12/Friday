"""Prompt Loader - Charge et gère les prompts depuis fichiers.

Responsabilité unique : charger les prompts depuis le dossier prompts/.
Ne jamais écrire de prompt en dur dans le code.
"""

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class PromptLoader:
    """Charge les prompts depuis des fichiers markdown.

    Chaque prompt possède:
    - un nom
    - une version
    - un contenu
    - des paramètres (temperature, etc.)
    """

    def __init__(self, prompts_dir: Path) -> None:
        self._prompts_dir = prompts_dir
        self._cache: Dict[str, str] = {}
        self._metadata: Dict[str, Dict[str, Any]] = {}
        self._load_all()

    def _load_all(self) -> None:
        """Charge tous les prompts du dossier."""
        if not self._prompts_dir.exists():
            logger.warning(f"Dossier prompts non trouvé: {self._prompts_dir}")
            return

        for file_path in self._prompts_dir.glob("*.md"):
            name = file_path.stem
            content = file_path.read_text(encoding="utf-8")
            self._cache[name] = content

            # Extraire les métadonnées du header si présent
            metadata = self._extract_metadata(content)
            self._metadata[name] = metadata

            logger.info(f"Prompt chargé: {name} (v{metadata.get('version', '1.0')})")

    def _extract_metadata(self, content: str) -> Dict[str, Any]:
        """Extrait les métadonnées du header du prompt."""
        metadata: Dict[str, Any] = {"version": "1.0", "temperature": 0.2}

        lines = content.split("\n")
        for line in lines[:20]:  # Chercher dans les 20 premières lignes
            if line.startswith("Version :"):
                metadata["version"] = line.split(":")[1].strip()
            elif line.startswith("Temperature :"):
                try:
                    metadata["temperature"] = float(line.split(":")[1].strip())
                except ValueError:
                    pass
            elif line.startswith("Model :"):
                metadata["model"] = line.split(":")[1].strip()

        return metadata

    def get(self, name: str) -> str:
        """Récupère un prompt par son nom.

        Args:
            name: Nom du prompt (sans extension).

        Returns:
            Contenu du prompt.

        Raises:
            KeyError: Si le prompt n'existe pas.
        """
        if name not in self._cache:
            # Essayer de recharger
            file_path = self._prompts_dir / f"{name}.md"
            if file_path.exists():
                self._cache[name] = file_path.read_text(encoding="utf-8")
            else:
                raise KeyError(f"Prompt '{name}' non trouvé dans {self._prompts_dir}")

        return self._cache[name]

    def get_with_context(self, name: str, context: Dict[str, str]) -> str:
        """Récupère un prompt avec substitution de variables.

        Args:
            name: Nom du prompt.
            context: Dictionnaire de variables à substituer.

        Returns:
            Prompt formaté.
        """
        prompt = self.get(name)

        for key, value in context.items():
            placeholder = f"{{{key}}}"
            prompt = prompt.replace(placeholder, str(value))

        return prompt

    def get_metadata(self, name: str) -> Dict[str, Any]:
        """Retourne les métadonnées d'un prompt."""
        return dict(self._metadata.get(name, {}))

    def list_prompts(self) -> List[str]:
        """Liste tous les prompts disponibles."""
        return list(self._cache.keys())

    def reload(self, name: Optional[str] = None) -> None:
        """Recharge un prompt ou tous les prompts.

        Args:
            name: Nom du prompt à recharger, ou None pour tout recharger.
        """
        if name:
            file_path = self._prompts_dir / f"{name}.md"
            if file_path.exists():
                self._cache[name] = file_path.read_text(encoding="utf-8")
                self._metadata[name] = self._extract_metadata(self._cache[name])
                logger.info(f"Prompt rechargé: {name}")
        else:
            self._cache.clear()
            self._metadata.clear()
            self._load_all()
            logger.info("Tous les prompts rechargés")
