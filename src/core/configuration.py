"""Configuration centralisée de Friday V2.

Les modèles par défaut sont des identifiants OpenRouter validés et stables.
Ils peuvent être surchargés via le fichier .env.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from dotenv import load_dotenv


# ========== MODÈLES OPENROUTER (juillet 2026) ==========
# Principal: nvidia/nemotron-3-ultra-550b-a55b:free  — gratuit, puissant
# Vision: google/gemini-2.5-flash-lite               — léger, rapide, gratuit

DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
DEFAULT_VISION_MODEL = "google/gemini-2.5-flash-lite"
DEFAULT_FALLBACKS = [
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "google/gemini-2.5-flash-lite",
]


@dataclass(frozen=True)
class LLMConfig:
    """Configuration des providers LLM."""
    provider: str = "openrouter"
    api_key: str = ""
    model: str = DEFAULT_MODEL
    vision_model: str = DEFAULT_VISION_MODEL
    max_tokens: int = 4096
    temperature: float = 0.2
    timeout: int = 60
    fallback_models: List[str] = field(default_factory=lambda: list(DEFAULT_FALLBACKS))


@dataclass(frozen=True)
class VoiceConfig:
    """Configuration du système vocal."""
    stt_model: str = "base"
    stt_language: str = "fr"
    tts_voice: str = "fr-FR-HenriNeural"
    tts_rate: float = 1.0
    wake_word: Optional[str] = None
    push_to_talk: bool = True
    continuous_mode: bool = False


@dataclass(frozen=True)
class VisionConfig:
    """Configuration du système de vision."""
    capture_fps: int = 1
    ocr_language: str = "fra+eng"
    confidence_threshold: float = 0.7
    use_ui_automation: bool = True
    use_ocr: bool = True
    use_visual_detection: bool = False


@dataclass(frozen=True)
class SecurityConfig:
    """Configuration de sécurité."""
    confirm_critical: bool = True
    confirm_high: bool = True
    max_clicks_per_second: int = 20
    max_deletions_per_minute: int = 5
    protected_windows: List[str] = field(default_factory=lambda: [
        "Bitwarden", "KeePass", "1Password", "LastPass",
        "Microsoft Account", "Windows Security", "Gestionnaire d'identifiants",
    ])
    audit_enabled: bool = True


@dataclass(frozen=True)
class FridayConfig:
    """Configuration globale de Friday V2."""
    app_name: str = "Friday V2"
    version: str = "2.0.0"
    data_dir: Path = field(default_factory=lambda: Path("data"))
    log_dir: Path = field(default_factory=lambda: Path("logs"))
    prompts_dir: Path = field(default_factory=lambda: Path("prompts"))

    llm: LLMConfig = field(default_factory=LLMConfig)
    voice: VoiceConfig = field(default_factory=VoiceConfig)
    vision: VisionConfig = field(default_factory=VisionConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)

    @classmethod
    def from_env(cls, env_file: Optional[Path] = None) -> FridayConfig:
        """Charge la configuration depuis les variables d'environnement."""
        if env_file and env_file.exists():
            load_dotenv(env_file, override=True)
        else:
            load_dotenv(override=True)

        model = os.getenv("FRIDAY_LLM_MODEL", DEFAULT_MODEL)
        vision_model = os.getenv("FRIDAY_LLM_VISION_MODEL", DEFAULT_VISION_MODEL)

        fallbacks_raw = os.getenv("FRIDAY_LLM_FALLBACK_MODELS", ",".join(DEFAULT_FALLBACKS))
        fallbacks = [m.strip() for m in fallbacks_raw.split(",") if m.strip()]

        return cls(
            llm=LLMConfig(
                provider=os.getenv("FRIDAY_LLM_PROVIDER", "openrouter"),
                api_key=os.getenv("FRIDAY_LLM_API_KEY", ""),
                model=model,
                vision_model=vision_model,
                max_tokens=int(os.getenv("FRIDAY_LLM_MAX_TOKENS", "4096")),
                temperature=float(os.getenv("FRIDAY_LLM_TEMPERATURE", "0.2")),
                fallback_models=fallbacks,
            ),
            voice=VoiceConfig(
                stt_language=os.getenv("FRIDAY_VOICE_LANGUAGE", "fr"),
                tts_voice=os.getenv("FRIDAY_VOICE_TTS_VOICE", "fr-FR-HenriNeural"),
                push_to_talk=os.getenv("FRIDAY_VOICE_PUSH_TO_TALK", "true").lower() == "true",
            ),
        )
