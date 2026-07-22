"""Plugin Manager - Gestion dynamique des plugins.

Responsabilité unique : charger, gérer et exécuter les plugins.
"""

import importlib.util
import inspect
import logging
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Type

from ..agent.interfaces import ExecutionResult, RiskLevel
from ..tools.base_tool import BaseTool

logger = logging.getLogger(__name__)


@dataclass
class PluginInfo:
    """Métadonnées d'un plugin."""
    name: str
    version: str
    description: str
    author: str
    entry_point: str
    enabled: bool = True
    dependencies: List[str] = field(default_factory=list)
    path: Path = field(default_factory=Path)


class FridayPlugin(ABC):
    """Classe de base pour tous les plugins Friday.

    Un plugin peut:
    - Ajouter des outils
    - Ajouter des commandes
    - S'abonner aux événements
    - Étendre le comportement de Friday
    """

    name: str = ""
    version: str = "1.0"
    description: str = ""
    author: str = ""

    def __init__(self, container: Any) -> None:
        self._container = container
        self._enabled = True

    @abstractmethod
    def initialize(self) -> None:
        """Initialise le plugin. Appelé au chargement."""
        pass

    @abstractmethod
    def shutdown(self) -> None:
        """Arrête proprement le plugin."""
        pass

    def get_tools(self) -> List[BaseTool]:
        """Retourne les outils fournis par ce plugin."""
        return []

    def get_commands(self) -> Dict[str, callable]:
        """Retourne les commandes CLI fournies par ce plugin."""
        return {}

    def on_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        """Gestionnaire d'événements."""
        pass


class PluginManager:
    """Gestionnaire central des plugins.

    Responsabilité unique : charger et gérer les plugins.
    """

    def __init__(self, plugins_dir: Path, container: Any) -> None:
        self._plugins_dir = plugins_dir
        self._container = container
        self._plugins: Dict[str, FridayPlugin] = {}
        self._infos: Dict[str, PluginInfo] = {}
        self._tools: Dict[str, BaseTool] = {}

    def load_all(self) -> List[PluginInfo]:
        """Charge tous les plugins du dossier plugins/.

        Returns:
            Liste des plugins chargés.
        """
        if not self._plugins_dir.exists():
            self._plugins_dir.mkdir(parents=True, exist_ok=True)
            logger.info(f"Dossier plugins créé: {self._plugins_dir}")
            return []

        loaded: List[PluginInfo] = []

        for plugin_dir in self._plugins_dir.iterdir():
            if not plugin_dir.is_dir():
                continue

            try:
                info = self._load_plugin(plugin_dir)
                if info:
                    loaded.append(info)
            except Exception as e:
                logger.error(f"Erreur chargement plugin {plugin_dir.name}: {e}")

        logger.info(f"{len(loaded)} plugins chargés")
        return loaded

    def _load_plugin(self, plugin_dir: Path) -> Optional[PluginInfo]:
        """Charge un plugin depuis son dossier.

        Args:
            plugin_dir: Dossier du plugin.

        Returns:
            Info du plugin chargé, ou None.
        """
        # Chercher le fichier principal
        init_file = plugin_dir / "__init__.py"
        main_file = plugin_dir / f"{plugin_dir.name}.py"

        entry_file = init_file if init_file.exists() else main_file
        if not entry_file.exists():
            logger.warning(f"Point d'entrée non trouvé pour {plugin_dir.name}")
            return None

        # Charger le module dynamiquement
        spec = importlib.util.spec_from_file_location(
            f"friday.plugins.{plugin_dir.name}", entry_file
        )
        if not spec or not spec.loader:
            return None

        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)

        # Trouver la classe du plugin
        plugin_class = None
        for name, obj in inspect.getmembers(module):
            if (inspect.isclass(obj) and 
                issubclass(obj, FridayPlugin) and 
                obj is not FridayPlugin):
                plugin_class = obj
                break

        if not plugin_class:
            logger.warning(f"Aucune classe plugin trouvée dans {plugin_dir.name}")
            return None

        # Instancier le plugin
        plugin = plugin_class(self._container)

        info = PluginInfo(
            name=plugin.name or plugin_dir.name,
            version=plugin.version,
            description=plugin.description,
            author=plugin.author,
            entry_point=str(entry_file),
            path=plugin_dir,
        )

        # Vérifier les dépendances
        for dep in info.dependencies:
            if dep not in self._plugins:
                logger.warning(f"Dépendance manquante: {dep} pour {info.name}")

        # Initialiser
        plugin.initialize()

        # Enregistrer les outils
        for tool in plugin.get_tools():
            self._tools[tool.name] = tool
            logger.info(f"Outil plugin enregistré: {tool.name}")

        self._plugins[info.name] = plugin
        self._infos[info.name] = info

        logger.info(f"Plugin chargé: {info.name} v{info.version}")
        return info

    def unload(self, name: str) -> bool:
        """Décharge un plugin.

        Args:
            name: Nom du plugin.

        Returns:
            True si déchargé avec succès.
        """
        if name not in self._plugins:
            return False

        plugin = self._plugins[name]

        try:
            plugin.shutdown()
        except Exception as e:
            logger.error(f"Erreur arrêt plugin {name}: {e}")

        # Retirer les outils
        for tool in plugin.get_tools():
            self._tools.pop(tool.name, None)

        del self._plugins[name]
        del self._infos[name]

        logger.info(f"Plugin déchargé: {name}")
        return True

    def get_plugin(self, name: str) -> Optional[FridayPlugin]:
        """Récupère un plugin par son nom."""
        return self._plugins.get(name)

    def get_tool(self, name: str) -> Optional[BaseTool]:
        """Récupère un outil plugin par son nom."""
        return self._tools.get(name)

    def list_plugins(self) -> List[PluginInfo]:
        """Liste tous les plugins."""
        return list(self._infos.values())

    def list_tools(self) -> List[BaseTool]:
        """Liste tous les outils des plugins."""
        return list(self._tools.values())

    def enable(self, name: str) -> None:
        """Active un plugin."""
        if name in self._infos:
            self._infos[name].enabled = True
            logger.info(f"Plugin activé: {name}")

    def disable(self, name: str) -> None:
        """Désactive un plugin."""
        if name in self._infos:
            self._infos[name].enabled = False
            logger.info(f"Plugin désactivé: {name}")

    def broadcast_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        """Diffuse un événement à tous les plugins."""
        for name, plugin in self._plugins.items():
            if self._infos[name].enabled:
                try:
                    plugin.on_event(event_type, payload)
                except Exception as e:
                    logger.error(f"Erreur event dans {name}: {e}")
