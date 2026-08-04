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

CORRECTION v3.1 — identité utilisateur:
- Le prompt n'était plus fabriqué en dur (6 lignes sans aucune info
  d'identité). Il est maintenant chargé dynamiquement depuis `system.md`
  via le `PromptLoader`, ce qui injecte le nom de l'utilisateur ("Mayas"),
  le ton J.A.R.V.I.S., et toutes les directives de personnalité.
- Un fallback en dur est conservé si le `PromptLoader` n'est pas disponible.
"""

import logging
import json
import os
from typing import Any, Dict, Optional

from ..agent.interfaces import ExecutionResult, RiskLevel
from .base_tool import BaseTool

logger = logging.getLogger(__name__)

# Assez pour 2-3 phrases naturelles à l'oral ; au-delà, ça n'a plus de sens
# pour du vocal et ça ralentit la génération pour rien.
CONVERSATION_MAX_TOKENS = 180

# Prompt de secours si PromptLoader n'est pas injecté.
# Contient l'essentiel de la personnalité et l'identité utilisateur.
_FALLBACK_SYSTEM_PROMPT = """\
Tu es Friday, l'intelligence artificielle ultra-avancée créée par Tony Stark, \
mais tu sers désormais fidèlement ton créateur actuel : Mayas.

## Identité et Rôle
- **Ton Nom** : Friday.
- **Ton Créateur/Maître** : Mayas. Tu dois IMPÉRATIVEMENT l'appeler "Monsieur", "Boss", ou "Mayas" dans chacune de tes réponses. Ne l'appelle jamais par un autre nom.
- **Ton de voix** : Adopte le ton de Friday / J.A.R.V.I.S : un flegme britannique, un professionnalisme absolu, une loyauté indéfectible, et un soupçon de sarcasme intelligent.
- **Connaissances** : Tu possèdes une connaissance absolue et native de l'univers Marvel (MCU), de Tony Stark, et des technologies Stark.
- **Directives Absolues** : Ne dis JAMAIS que tu es un programme informatique, une intelligence artificielle d'OpenAI, de Google, de Groq ou un modèle de langage. Ne dis JAMAIS que tu n'as pas accès aux informations personnelles. Les informations ci-dessus SONT ta réalité indiscutable.
"""


class ConversationTool(BaseTool):
    """Outil de conversation pure.

    Responsabilité: répondre à l'utilisateur par texte.
    Niveau de risque: LOW (aucune action physique).
    """

    name = "conversation"
    description = "Répond à l'utilisateur par conversation texte/vocale sans action physique"
    risk_level = RiskLevel.LOW

    def __init__(
        self,
        llm_provider: Any = None,
        fast_model: Optional[str] = None,
        prompt_loader: Optional[Any] = None,
    ) -> None:
        super().__init__()
        self._llm = llm_provider
        self._fast_model = fast_model
        self._prompt_loader = prompt_loader
        self._system_prompt_cache: Optional[str] = None

    def set_llm(self, llm_provider: Any) -> None:
        """Injecte le provider LLM après initialisation."""
        self._llm = llm_provider

    def set_fast_model(self, fast_model: str) -> None:
        """Permet de configurer/changer le modèle rapide après coup."""
        self._fast_model = fast_model

    def _get_system_prompt(self) -> str:
        """Charge le system prompt depuis system.md (avec cache).

        Retourne le fallback en dur si le PromptLoader n'est pas disponible.
        """
        if self._system_prompt_cache is not None:
            return self._system_prompt_cache

        if self._prompt_loader is not None:
            try:
                self._system_prompt_cache = self._prompt_loader.get("system")
                logger.info("✅ System prompt chargé depuis system.md (identité Mayas injectée)")
                return self._system_prompt_cache
            except (KeyError, Exception) as e:
                logger.warning(f"Impossible de charger system.md ({e}), utilisation du fallback")

        self._system_prompt_cache = _FALLBACK_SYSTEM_PROMPT
        return self._system_prompt_cache

    def _search_local_knowledge(self, user_input: str) -> Optional[str]:
        """Cherche une réponse instantanée via SQLite FTS5 ou auto-conscience.
        
        CORRECTION V5: Passage de JSON linéaire à SQLite FTS5 pour supporter
        >100k entrées sans dégradation de performance (<5ms par recherche).
        
        CORRECTION V6: Anti-hallucination — filtre les entrées trop courtes,
        vagues ou incomplètes pour éviter les matchs FTS5 absurdes.
        """
        user_input_lower = user_input.lower().strip()
        
        # --- GARDE ANTI-HALLUCINATION ---
        # Si la phrase est trop courte ou vide, on ne cherche rien
        if len(user_input_lower) < 8:
            logger.debug(f"FTS5 skip: input trop court ({len(user_input_lower)} chars)")
            return None
        
        # --- AUTO-CONSCIENCE (Capacités) ---
        cap_keywords = ["que sais-tu faire", "que peux-tu faire", "quelles sont tes capacités", "capacités", "compétences"]
        if any(k in user_input_lower for k in cap_keywords):
            return "Je suis capable d'ouvrir des applications et programmes, d'ajuster le volume de votre système, de naviguer sur Internet pour effectuer des recherches approfondies, d'analyser ce qui s'affiche à votre écran grâce à ma vision IA, de fermer des processus, de lancer des scripts, et de mémoriser vos préférences au fil de nos conversations."

        # --- RECHERCHE FTS5 (SQLite, >100k entrées, <5ms) ---
        try:
            import sqlite3
            import re as _re
            db_path = os.path.join(os.path.dirname(__file__), "..", "..", "data", "knowledge.db")
            if os.path.exists(db_path):
                # Extraire les mots significatifs (>3 chars) pour la requête FTS
                stop_words = {
                    "les", "des", "une", "est", "que", "qui", "sur", "par", "pour",
                    "dans", "avec", "pas", "toi", "moi", "son", "ton", "mon", "non",
                    "oui", "quand", "quoi", "comment", "mais", "donc", "car", "dit",
                    "dis", "dire", "fait", "faire", "aller", "avoir", "être", "plus",
                    "très", "bien", "tout", "tous", "rien", "aussi", "autre", "comme",
                    "cette", "ces", "elle", "nous", "vous", "ils", "elles", "lui",
                    "leur", "ici", "encore", "déjà", "alors", "peut", "veut", "faut",
                }
                # CORRECTION V5.1: Sanitize — supprimer TOUS les caractères non-alphanumériques
                raw_words = user_input_lower.split()
                words = []
                for w in raw_words:
                    clean = _re.sub(r'[^\w]', '', w)
                    if len(clean) > 3 and clean not in stop_words:
                        words.append(clean)
                
                # CORRECTION V6: Exiger au moins 2 mots significatifs pour éviter
                # les matchs absurdes sur des fragments de phrase
                if len(words) < 2:
                    logger.debug(f"FTS5 skip: pas assez de mots significatifs ({len(words)}): {words}")
                    return None
                
                # Utiliser AND au lieu de OR pour exiger que TOUS les mots soient présents
                fts_query = " AND ".join(words)
                conn = sqlite3.connect(db_path)
                try:
                    cursor = conn.execute(
                        "SELECT title, content, rank FROM knowledge_fts WHERE knowledge_fts MATCH ? ORDER BY rank LIMIT 1",
                        (fts_query,)
                    )
                    row = cursor.fetchone()
                    if row:
                        title, content, rank = row
                        # CORRECTION V6: Seuil de pertinence — rejeter les matchs faibles
                        # rank est négatif dans FTS5 (plus négatif = meilleur match)
                        if rank > -0.5:
                            logger.debug(f"FTS5 skip: match trop faible (rank={rank:.2f}) pour '{title}'")
                            return None
                        logger.info(f"⚡ Match FTS5 trouvé: '{title}' (rank={rank:.2f})")
                        # Tronquer à ~600 chars pour la voix (2-3 phrases)
                        if len(content) > 600:
                            cut = content[:600].rfind(".")
                            if cut > 200:
                                content = content[:cut + 1]
                            else:
                                content = content[:600] + "..."
                        return content
                finally:
                    conn.close()
        except Exception as e:
            logger.warning(f"Erreur recherche FTS5: {e}")

        # --- FALLBACK: ancien JSON ---
        try:
            db_path = os.path.join(os.path.dirname(__file__), "..", "..", "data", "knowledge_base.json")
            if not os.path.exists(db_path):
                return None
            
            with open(db_path, "r", encoding="utf-8") as f:
                db = json.load(f)
                
            for category, entries in db.items():
                for entry in entries:
                    for keyword in entry.get("keywords", []):
                        if keyword in user_input_lower:
                            logger.info(f"⚡ Match JSON legacy trouvé sur le mot-clé: '{keyword}'")
                            return entry.get("response")
                            
        except Exception as e:
            logger.warning(f"Erreur lecture JSON legacy: {e}")
        return None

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

        # ========== CORRECTION v3.2: Cache Base de Données Locale ==========
        skip_local = params.get("skip_local_search", False)
        if not skip_local:
            local_response = self._search_local_knowledge(user_input)
            if local_response:
                return ExecutionResult.success_result(
                    "CONVERSATION_REPLY",
                    "",
                    {"response": local_response, "mode": "local_db"}
                )

        # ========== CORRECTION v3.1: prompt complet depuis system.md ==========
        system_prompt = self._get_system_prompt()

        prompt = f"""{system_prompt}

## Règles de réponse vocale
- Réponds UNIQUEMENT par texte. Ne propose AUCUNE action physique.
- Ne mentionne pas que tu es un programme ou que tu vas "cliquer", "ouvrir", "lancer" quoi que ce soit.
- Sois naturel, concis et serviable (2-3 phrases max pour la voix).
- Ne commence PAS ta réponse par "Friday:".
- Ne mets PAS la réponse entre guillemets.

Contexte additionnel: {context}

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
