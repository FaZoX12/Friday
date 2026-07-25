"""Configuration centralisée de Friday V2.

Les modèles par défaut sont des identifiants OpenRouter validés et stables.
Ils peuvent être surchargés via le fichier .env.

CORRECTION v2.2: ajout de la configuration STT — Groq Whisper Large v3 Turbo
en fournisseur cloud primaire (gratuit, très rapide, multilingue), avec
repli automatique sur faster-whisper en local si indisponible.

CORRECTION v2.3 — latence: ajout de `fast_model` (modèle LLM dédié aux
réponses conversationnelles, découplé du modèle de planification) et de
`silence_timeout` (VAD) configurable.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from dotenv import load_dotenv


# ========== MODÈLES OPENROUTER (juillet 2026) ==========
DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
DEFAULT_VISION_MODEL = "google/gemini-2.5-flash-lite"
# Modèle utilisé pour les réponses CONVERSATIONNELLES (vocales) — doit être
# rapide avant tout. La planification (moins sensible à la latence, c'est du
# calcul en arrière-plan) continue d'utiliser DEFAULT_MODEL.
DEFAULT_FAST_MODEL = "google/gemini-2.5-flash-lite"
DEFAULT_FALLBACKS = [
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "google/gemini-2.5-flash-lite",
]

# ========== STT (juillet 2026) ==========
DEFAULT_GROQ_STT_MODEL = "whisper-large-v3-turbo"
DEFAULT_LOCAL_STT_MODEL = "small"
DEFAULT_STT_VOCABULARY = (
    "Friday, Chrome, Discord, YouTube, Spotify, Firefox, Squeezie, "
    "Notepad, Windows, OpenRouter, Groq"
)


@dataclass(frozen=True)
class LLMConfig:
    """Configuration des providers LLM."""
    provider: str = "openrouter"
    api_key: str = ""
    model: str = DEFAULT_MODEL
    vision_model: str = DEFAULT_VISION_MODEL
    # ========== AJOUT v2.3: modèle rapide dédié à la conversation vocale ==========
    fast_model: str = DEFAULT_FAST_MODEL
    max_tokens: int = 4096
    temperature: float = 0.2
    timeout: int = 60
    fallback_models: List[str] = field(default_factory=lambda: list(DEFAULT_FALLBACKS))


@dataclass(frozen=True)
class VoiceConfig:
    """Configuration du système vocal."""
    stt_model: str = DEFAULT_LOCAL_STT_MODEL
    stt_language: str = "fr"
    tts_voice: str = "fr-FR-HenriNeural"
    tts_rate: float = 1.0
    wake_word: Optional[str] = None
    push_to_talk: bool = True
    continuous_mode: bool = False

    stt_provider: str = "auto"  # "auto" | "groq" | "local"
    groq_api_key: str = ""
    groq_stt_model: str = DEFAULT_GROQ_STT_MODEL
    stt_vocabulary_hint: str = DEFAULT_STT_VOCABULARY
    local_stt_beam_size: int = 1

    # ========== AJOUT v2.3: latence VAD ==========
    # Durée de silence après la parole avant de considérer l'enregistrement
    # terminé. Réduit légèrement le défaut (1.5s -> 1.2s) pour gagner en
    # réactivité; reste ajustable si ça coupe la parole trop tôt.
    silence_timeout: float = 1.2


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
        fast_model = os.getenv("FRIDAY_LLM_FAST_MODEL", DEFAULT_FAST_MODEL)

        fallbacks_raw = os.getenv("FRIDAY_LLM_FALLBACK_MODELS", ",".join(DEFAULT_FALLBACKS))
        fallbacks = [m.strip() for m in fallbacks_raw.split(",") if m.strip()]

        groq_api_key = os.getenv("FRIDAY_STT_GROQ_API_KEY", os.getenv("GROQ_API_KEY", ""))
        stt_provider = os.getenv("FRIDAY_STT_PROVIDER", "auto").strip().lower()

        return cls(
            llm=LLMConfig(
                provider=os.getenv("FRIDAY_LLM_PROVIDER", "openrouter"),
                api_key=os.getenv("FRIDAY_LLM_API_KEY", ""),
                model=model,
                vision_model=vision_model,
                fast_model=fast_model,
                max_tokens=int(os.getenv("FRIDAY_LLM_MAX_TOKENS", "4096")),
                temperature=float(os.getenv("FRIDAY_LLM_TEMPERATURE", "0.2")),
                fallback_models=fallbacks,
            ),
            voice=VoiceConfig(
                stt_model=os.getenv("FRIDAY_STT_LOCAL_MODEL", DEFAULT_LOCAL_STT_MODEL),
                stt_language=os.getenv("FRIDAY_VOICE_LANGUAGE", "fr"),
                tts_voice=os.getenv("FRIDAY_VOICE_TTS_VOICE", "fr-FR-HenriNeural"),
                push_to_talk=os.getenv("FRIDAY_VOICE_PUSH_TO_TALK", "true").lower() == "true",
                stt_provider=stt_provider,
                groq_api_key=groq_api_key,
                groq_stt_model=os.getenv("FRIDAY_STT_GROQ_MODEL", DEFAULT_GROQ_STT_MODEL),
                stt_vocabulary_hint=os.getenv("FRIDAY_STT_VOCABULARY", DEFAULT_STT_VOCABULARY),
                local_stt_beam_size=int(os.getenv("FRIDAY_STT_LOCAL_BEAM_SIZE", "1")),
                silence_timeout=float(os.getenv("FRIDAY_VOICE_SILENCE_TIMEOUT", "1.2")),
            ),
        )
