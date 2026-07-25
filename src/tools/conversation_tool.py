"""Conversation Tool — Répond à l'utilisateur sans action physique.

Cet outil est le SEUL qui ne touche pas à l'OS.
Il génère une réponse texte/vocale via le LLM.

CORRECTION v2.3 — latence:
- Utilise désormais un modèle LLM RAPIDE dédié (fast_model) pour les
  réponses conversationnelles, distinct du modèle "principal" utilisé pour
  la planification (qui peut se permettre plus de latence, c'est un calcul
  en arrière-plan avant l'action, pas une interaction vocale directe).
  Sans ce découplage — et sans la correction du bug de fallback dans
  OpenRouterProvider — Friday utilisait systématiquement un modèle gratuit
  "ultra" 550B en tête de routage, d'où les ~11s observées.
- max_tokens réduit à 180 (au lieu de 512): une réponse vocale de 2-3
  phrases n'a jamais besoin d'autant de tokens, et générer moins de tokens
  réduit mécaniquement le temps de réponse.
"""

import logging
from typing import Any, Dict, Optional

from ..agent.interfaces import ExecutionResult, RiskLevel
from .base_tool import BaseTool

logger = logging.getLogger(__name__)

# Assez pour 2-3 phrases naturelles à l'oral ; au-delà, ça n'a plus de sens
# pour du vocal et ça ralentit la génération pour rien.
CONVERSATION_MAX_TOKENS = 180


class ConversationTool(BaseTool):
    """Outil de conversation pure.

    Responsabilité: répondre à l'utilisateur par texte.
    Niveau de risque: LOW (aucune action physique).
    """

    name = "conversation"
    description = "Répond à l'utilisateur par conversation texte/vocale sans action physique"
    risk_level = RiskLevel.LOW

    def __init__(self, llm_provider: Any = None, fast_model: Optional[str] = None) -> None:
        super().__init__()
        self._llm = llm_provider
        self._fast_model = fast_model

    def set_llm(self, llm_provider: Any) -> None:
        """Injecte le provider LLM après initialisation."""
        self._llm = llm_provider

    def set_fast_model(self, fast_model: str) -> None:
        """Permet de configurer/changer le modèle rapide après coup."""
        self._fast_model = fast_model

    def _execute_impl(self, params: Dict[str, Any]) -> ExecutionResult:
        """Génère une réponse conversationnelle."""
        user_input = params.get("text", "")
        context = params.get("context", "")

        if not self._llm:
            return ExecutionResult.success_result(
                "CONVERSATION_REPLY",
                "",
                {"response": f"Friday a reçu: {user_input}", "mode": "fallback"}
            )

        prompt = f"""Tu es Friday, un assistant IA personnel inspiré de Jarvis.

Règles ABSOLUES:
- Réponds UNIQUEMENT par texte. Ne propose AUCUNE action physique.
- Ne mentionne pas que tu es un programme ou que tu vas "cliquer", "ouvrir", "lancer" quoi que ce soit.
- Sois naturel, concis et serviable (2-3 phrases max pour la voix).
- Ne commence PAS ta réponse par "Friday:".
- Ne mets PAS la réponse entre guillemets.

Contexte: {context}
Utilisateur: {user_input}

Friday:"""

        generate_kwargs: Dict[str, Any] = {
            "temperature": 0.7,
            "max_tokens": CONVERSATION_MAX_TOKENS,
        }
        # ========== CORRECTION latence: force le modèle rapide s'il est configuré ==========
        if self._fast_model:
            generate_kwargs["model"] = self._fast_model

        try:
            response = self._llm.generate(prompt, **generate_kwargs)
            response = response.strip()

            # ========== DÉTECTION ERREUR API ==========
            if response.startswith("ERREUR_API:"):
                error_msg = response.replace("ERREUR_API: ", "")
                logger.error(f"Erreur API propagée: {error_msg}")
                return ExecutionResult.failure_result(
                    "API_ERROR",
                    "",
                    {"error": error_msg, "response": "Désolé, j'ai rencontré un problème de connexion."}
                )

            if response.startswith("Erreur"):
                logger.error(f"Erreur LLM: {response}")
                return ExecutionResult.failure_result(
                    "LLM_ERROR",
                    "",
                    {"error": response, "response": "Je suis désolé, j'ai un problème technique."}
                )

            # ========== NETTOYAGE AGRESSIF DES ARTEFACTS ==========
            if response.lower().startswith("friday:"):
                response = response[7:].strip()

            if response.startswith('"') and response.endswith('"') and len(response) > 2:
                response = response[1:-1].strip()
            if response.startswith("'") and response.endswith("'") and len(response) > 2:
                response = response[1:-1].strip()

            for prefix in ("**", "*", "```", "`"):
                if response.startswith(prefix):
                    response = response[len(prefix):].strip()
                if response.endswith(prefix):
                    response = response[:-len(prefix)].strip()

            logger.info(f"💬 Réponse conversation: {response[:100]}...")

            return ExecutionResult.success_result(
                "CONVERSATION_REPLY",
                "",
                {"response": response, "mode": "llm"}
            )

        except Exception as e:
            logger.error(f"Erreur conversation LLM: {e}")
            return ExecutionResult.failure_result(
                "CONVERSATION_ERROR",
                "",
                f"Erreur technique: {e}"
            )

    def validate_params(self, params: Dict[str, Any]) -> bool:
        """Valide les paramètres."""
        return "text" in params
