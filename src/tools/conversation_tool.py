"""Conversation Tool — Répond à l'utilisateur sans action physique.

Cet outil est le SEUL qui ne touche pas à l'OS.
Il génère une réponse texte/vocale via le LLM.
"""

import logging
from typing import Any, Dict

from ..agent.interfaces import ExecutionResult, RiskLevel
from .base_tool import BaseTool

logger = logging.getLogger(__name__)


class ConversationTool(BaseTool):
    """Outil de conversation pure.

    Responsabilité: répondre à l'utilisateur par texte.
    Niveau de risque: LOW (aucune action physique).
    """

    name = "conversation"
    description = "Répond à l'utilisateur par conversation texte/vocale sans action physique"
    risk_level = RiskLevel.LOW

    def __init__(self, llm_provider: Any = None) -> None:
        super().__init__()
        self._llm = llm_provider

    def set_llm(self, llm_provider: Any) -> None:
        """Injecte le provider LLM après initialisation."""
        self._llm = llm_provider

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

        try:
            response = self._llm.generate(prompt, temperature=0.7, max_tokens=512)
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
            # Supprimer le préfixe "Friday:" si le LLM l'a généré malgré l'instruction
            if response.lower().startswith("friday:"):
                response = response[7:].strip()

            # Supprimer les guillemets englobants
            if response.startswith('"') and response.endswith('"') and len(response) > 2:
                response = response[1:-1].strip()
            if response.startswith("'") and response.endswith("'") and len(response) > 2:
                response = response[1:-1].strip()

            # Supprimer les balises markdown courantes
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
