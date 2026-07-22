"""Bootstrap - Assemble tous les composants."""

import logging
from pathlib import Path
from typing import Any, Tuple

from src.core.configuration import FridayConfig
from src.core.container import Container
from src.core.event_bus import EventBus
from src.core.logger import setup_logging
from src.core.status import StatusProvider

from src.agent.conversation_manager import ConversationManager
from src.agent.execution_engine import ExecutionEngine
from src.agent.goal_manager import GoalManager
from src.agent.planner import TaskPlanner
from src.agent.scheduler import Scheduler
from src.agent.state_machine import StateMachine

from src.llm.openrouter_provider import OpenRouterProvider

from src.memory.long_term_memory import LongTermMemory
from src.memory.working_memory import WorkingMemory

from src.security.manager import SecurityManager

from src.tools.registry import ToolRegistry
from src.tools.mouse_tool import MouseTool
from src.tools.keyboard_tool import KeyboardTool
from src.tools.browser_tool import BrowserTool
from src.tools.internet_tool import InternetTool
from src.tools.system_tool import SystemTool

from src.validation.engine import ValidationEngine

from src.vision.capture import ScreenCapture
from src.vision.screen_state import ScreenStateBuilder
from src.vision.vision_system import VisionSystem

from src.voice.manager import VoiceManager
from src.voice.stt_engine import STTEngine
from src.voice.tts_engine import TTSEngine

logger = logging.getLogger(__name__)


def bootstrap(database_path: Path) -> Tuple[Any, ...]:
    """Bootstrap Friday V2 - Assemble tous les composants.

    Cette fonction est le point d'entrée unique pour initialiser
    tout le système Friday V2 selon l'architecture définie.

    Args:
        database_path: Chemin vers la base de données SQLite.

    Returns:
        Tuple contenant:
        - container: Container d'injection de dépendances
        - conversation_manager: Gestionnaire de conversation
        - runtime: État du runtime
        - confirmation_handler: Gestionnaire de confirmation
        - status_provider: Fournisseur de statut
        - prompt_loader: Chargeur de prompts
        - voice_manager: Gestionnaire vocal
    """

    # 1. Configuration
    config = FridayConfig.from_env()

    # 2. Logging
    setup_logging(config.log_dir)
    logger.info("=" * 50)
    logger.info("🤖 Friday V2 - Démarrage")
    logger.info("=" * 50)

    # 3. Container DI
    container = Container()

    # 4. Core
    event_bus = EventBus()
    status_provider = StatusProvider()

    # 5. LLM Provider
    llm_provider = OpenRouterProvider(
        api_key=config.llm.api_key,
        model=config.llm.model,
        vision_model=config.llm.vision_model,
        max_tokens=config.llm.max_tokens,
        temperature=config.llm.temperature,
    )

    # 6. Memory
    long_term_memory = LongTermMemory(database_path)
    working_memory = WorkingMemory()

    # 7. Vision System
    screen_capture = ScreenCapture()
    screen_state_builder = ScreenStateBuilder()
    vision_system = VisionSystem(screen_capture, screen_state_builder)

    # 8. Tool Registry
    tool_registry = ToolRegistry()
    tool_registry.register(MouseTool())
    tool_registry.register(KeyboardTool())
    tool_registry.register(BrowserTool())
    tool_registry.register(InternetTool())
    tool_registry.register(SystemTool())

    # 9. Security
    security_manager = SecurityManager(config.security)

    # 10. Agent Core
    state_machine = StateMachine()
    scheduler = Scheduler()
    validation_engine = ValidationEngine()

    execution_engine = ExecutionEngine(
        state_machine=state_machine,
        scheduler=scheduler,
        vision_provider=vision_system,
        tool_registry=tool_registry,
        security_manager=security_manager,
        validator=validation_engine,
    )

    goal_manager = GoalManager()

    conversation_manager = ConversationManager(
        goal_manager=goal_manager,
        execution_engine=execution_engine,
    )

    # 11. Voice
    stt_engine = STTEngine(
        model_size=config.voice.stt_model,
        language=config.voice.stt_language,
    )
    tts_engine = TTSEngine(
        voice=config.voice.tts_voice,
    )
    voice_manager = VoiceManager(stt_engine, tts_engine)

    # 12. Enregistrer dans le container
    container.register(FridayConfig, config)
    container.register(EventBus, event_bus)
    container.register(StatusProvider, status_provider)
    container.register(LongTermMemory, long_term_memory)
    container.register(WorkingMemory, working_memory)
    container.register(SecurityManager, security_manager)

    logger.info("✅ Bootstrap terminé - Friday V2 prêt")

    return (
        container,
        conversation_manager,
        state_machine,
        security_manager,
        status_provider,
        None,  # prompt_loader (sera implémenté)
        voice_manager,
    )
