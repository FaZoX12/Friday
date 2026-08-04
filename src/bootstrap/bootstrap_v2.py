"""Bootstrap V2 — Assemble tous les composants."""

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
from src.llm.prompt_loader import PromptLoader

from src.memory.long_term_memory import LongTermMemory
from src.memory.working_memory import WorkingMemory

from src.plugins.manager import PluginManager

from src.security.manager import SecurityManager

from src.tools.registry import ToolRegistry
from src.tools.mouse_tool import MouseTool
from src.tools.keyboard_tool import KeyboardTool
from src.tools.browser_tool import BrowserTool
from src.tools.internet_tool import InternetTool
from src.tools.system_tool import SystemTool
from src.tools.conversation_tool import ConversationTool

from src.validation.engine import ValidationEngine

from src.vision.capture import ScreenCapture
from src.vision.screen_state import ScreenStateBuilder
from src.vision.vision_system import VisionSystem

from src.voice.manager import VoiceManager
from src.voice.stt_engine import STTEngine
from src.voice.tts_engine import TTSEngine

logger = logging.getLogger(__name__)


def bootstrap_v2(database_path: Path, prompts_dir: Path, plugins_dir: Path) -> Tuple[Any, ...]:
    """Bootstrap Friday V2 complet."""

    config = FridayConfig.from_env()
    setup_logging(config.log_dir)
    logger.info("=" * 60)
    logger.info("🤖 Friday V2 — Démarrage")
    logger.info("=" * 60)

    logger.info(f"🧠 Modèle Principal (planification): {config.llm.model}")
    logger.info(f"⚡ Modèle Rapide (conversation):       {config.llm.fast_model}")
    logger.info(f"👁️  Modèle Vision:                     {config.llm.vision_model}")
    logger.info(f"🔄 Fallbacks:                          {', '.join(config.llm.fallback_models)}")
    if not config.llm.api_key:
        logger.warning("⚠️  Aucune clé API détectée! Crée un fichier .env")
    if not config.voice.groq_api_key:
        logger.warning(
            "⚠️  Aucune clé Groq (FRIDAY_STT_GROQ_API_KEY) — STT en mode local uniquement, "
            "plus lent. Clé gratuite sur https://console.groq.com"
        )

    container = Container()
    event_bus = EventBus()
    status_provider = StatusProvider()

    prompt_loader = PromptLoader(prompts_dir)
    logger.info(f"📋 Prompts chargés: {prompt_loader.list_prompts()}")

    llm_provider = OpenRouterProvider(
        api_key=config.llm.api_key,
        model=config.llm.model,
        vision_model=config.llm.vision_model,
        max_tokens=config.llm.max_tokens,
        temperature=config.llm.temperature,
        fallback_models=config.llm.fallback_models,
    )

    long_term_memory = LongTermMemory(database_path)
    working_memory = WorkingMemory()

    screen_capture = ScreenCapture()
    screen_state_builder = ScreenStateBuilder()
    vision_system = VisionSystem(screen_capture, screen_state_builder)

    tool_registry = ToolRegistry(llm_provider=llm_provider)
    tool_registry.register(MouseTool())
    tool_registry.register(KeyboardTool())

    browser_tool = BrowserTool()
    tool_registry.register(browser_tool)

    tool_registry.register(InternetTool())
    tool_registry.register(SystemTool(llm_provider=llm_provider, status_provider=status_provider))
    
    try:
        from src.tools.ui_control_tool import UIControlTool
        ui_ctrl = UIControlTool(status_provider)
        tool_registry.register(ui_ctrl)
        
        from src.tools.telemetry_tool import TelemetryTool
        tele_tool = TelemetryTool(status_provider)
        tool_registry.register(tele_tool)
    except Exception as e:
        logger.warning(f"Impossible de charger UIControl/Telemetry: {e}")

    from src.tools.diagnostic_tool import DiagnosticTool
    tool_registry.register(DiagnosticTool(status_provider=status_provider))

    # ========== CORRECTION v2.3: modèle rapide dédié pour la conversation ==========
    conversation_tool = ConversationTool(llm_provider, fast_model=config.llm.fast_model)
    tool_registry.register(conversation_tool)

    plugin_manager = PluginManager(plugins_dir, container)
    loaded_plugins = plugin_manager.load_all()

    for tool in plugin_manager.list_tools():
        tool_registry.register(tool)

    logger.info(f"🔌 Plugins chargés: {len(loaded_plugins)}")
    for p in loaded_plugins:
        logger.info(f"   - {p.name} v{p.version} by {p.author}")

    security_manager = SecurityManager(config.security)

    state_machine = StateMachine()
    scheduler = Scheduler()
    validation_engine = ValidationEngine(browser_tool=browser_tool)

    execution_engine = ExecutionEngine(
        state_machine=state_machine,
        scheduler=scheduler,
        vision_provider=vision_system,
        tool_registry=tool_registry,
        security_manager=security_manager,
        validator=validation_engine,
        llm_provider=llm_provider,
        prompt_loader=prompt_loader,
    )

    goal_manager = GoalManager()

    conversation_manager = ConversationManager(
        goal_manager=goal_manager,
        execution_engine=execution_engine,
    )

    # ========== CORRECTION v2.3: STT Groq + beam_size local réduit ==========
    stt_engine = STTEngine(
        model_size=config.voice.stt_model,
        language=config.voice.stt_language,
        groq_api_key=config.voice.groq_api_key,
        groq_model=config.voice.groq_stt_model,
        vocabulary_hint=config.voice.stt_vocabulary_hint,
        stt_provider=config.voice.stt_provider,
        local_beam_size=config.voice.local_stt_beam_size,
    )
    tts_engine = TTSEngine(
        voice=config.voice.tts_voice,
    )
    # ========== CORRECTION v2.3: silence_timeout configurable ==========
    voice_manager = VoiceManager(
        stt_engine, tts_engine, silence_timeout=config.voice.silence_timeout
    )

    container.register(FridayConfig, config)
    container.register(EventBus, event_bus)
    container.register(StatusProvider, status_provider)
    container.register(PromptLoader, prompt_loader)
    container.register(LongTermMemory, long_term_memory)
    container.register(WorkingMemory, working_memory)
    container.register(PluginManager, plugin_manager)
    container.register(SecurityManager, security_manager)

    logger.info("✅ Bootstrap V2 terminé — Friday V2 est prêt!")
    logger.info("=" * 60)

    return (
        container,
        conversation_manager,
        state_machine,
        security_manager,
        status_provider,
        prompt_loader,
        voice_manager,
        plugin_manager,
    )
