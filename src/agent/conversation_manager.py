"""Conversation Manager - Gère les interactions utilisateur.

Responsabilité unique: recevoir les demandes et coordonner.
Ne prend aucune décision d'automatisation.
"""

import logging
import uuid
import os
import json
import threading
from typing import Any, Dict, List, Optional

from .interfaces import ExecutionResult, Goal, RuntimeState
from .goal_manager import GoalManager
from .execution_engine import ExecutionEngine
from .state_machine import StateMachine

logger = logging.getLogger(__name__)


class ConversationManager:
    """Gère les conversations et soumet les demandes au système."""

    def __init__(
        self,
        goal_manager: GoalManager,
        execution_engine: ExecutionEngine,
    ) -> None:
        self._goal_manager = goal_manager
        self._execution_engine = execution_engine
        self._history: List[Dict[str, Any]] = []
        self._current_session_id: Optional[str] = None
        self._pending_context: Optional[str] = None

    def submit(self, user_input: str) -> ExecutionResult:
        """Soumet une demande utilisateur au système."""
        logger.info(f"Nouvelle demande: {user_input}")

        # ========== FUSION DE CONTEXTE HYBRIDE ==========
        if self._pending_context:
            logger.info(f"Fusion du contexte en attente: '{self._pending_context}' + '{user_input}'")
            user_input = f"{self._pending_context} {user_input}"
            self._pending_context = None
            logger.info(f"Demande fusionnée: {user_input}")

        # ========== DÉTECTION FALLBACK HYBRIDE ==========
        import re
        words = [w for w in re.sub(r'[^\w\s]', '', user_input.lower()).split() if len(w) > 2]
        
        if len(words) < 2 and not self._pending_context:
            logger.info("⚠️ Entrée vocale incomplète/brouillée détectée. Déclenchement du Fallback Hybride.")
            self._pending_context = user_input
            
            # Utiliser le StatusProvider pour demander le clavier à l'UI
            from ..core.status import StatusProvider
            # Trouver l'instance du status_provider via le bootstrap ou l'engine.
            # L'engine n'a pas accès direct au status_provider, mais on peut injecter
            # ou essayer de l'obtenir. Mieux : on retourne un résultat spécial qui sera
            # interprété, OU on passe par status_provider si on l'injecte.
            # L'engine l'a dans ses outils, mais on peut tricher en le passant.
            # Wait, `self._execution_engine` has `_status_provider`?
            # Let's check `execution_engine.py` later. For now, let's just return a direct ExecutionResult.
            
            return ExecutionResult.success_result(
                "FALLBACK_HYBRID",
                "",
                {"response": "Je n'ai pas bien compris ce mot spécifique, veuillez l'écrire via le clavier.", "keyboard_requested": True}
            )

        # ========== CORRECTION: Réinitialiser l'état si bloqué ==========
        state_machine = self._execution_engine._state_machine
        current = state_machine.current_state

        if current in (RuntimeState.FAILED, RuntimeState.COMPLETED, RuntimeState.INTERRUPTED):
            logger.info(f"🔄 État bloqué ({current.name}), réinitialisation vers IDLE")
            state_machine.force_reset()
        elif current != RuntimeState.IDLE:
            # Tenter une transition normale vers IDLE
            if not state_machine.transition_to(RuntimeState.IDLE):
                logger.warning(f"Impossible de revenir à IDLE depuis {current.name}, force reset")
                state_machine.force_reset()

        # Créer une session
        self._current_session_id = str(uuid.uuid4())[:8]

        # Extraire l'historique récent (les 3 derniers échanges)
        recent_history = self.get_history(limit=3)
        history_context = []
        for h in recent_history:
            history_context.append(f"User: {h['input']}")
            if h['result'] and h['result'].output and isinstance(h['result'].output, dict):
                resp = h['result'].output.get('response')
                if resp:
                    history_context.append(f"Friday: {resp}")
        # ========== INJECTION DE LA MÉMOIRE (Second Cerveau) ==========
        memory_str = self._load_memory()
        if memory_str:
            history_context.insert(0, f"[MÉMOIRE LONG TERME]: {memory_str}\n")
            
        history_str = "\n".join(history_context) if history_context else "Aucun historique."

        # ========== FAST-PATH V5: Bypass ExecutionEngine pour la conversation ==========
        # Si le planner détecte une intention conversationnelle, on saute directement
        # au ConversationTool sans passer par ExecutionEngine (qui ajouterait 3-5 
        # transitions d'état machine inutiles + overhead d'observation/validation).
        planner = self._execution_engine._planner
        intention = planner._detect_intention(user_input)
        
        if intention == "conversation":
            logger.info("⚡ FAST-PATH: conversation détectée, bypass ExecutionEngine")
            try:
                conv_tool = self._execution_engine._tools.get_tool("conversation")
                if conv_tool:
                    result = conv_tool.execute({
                        "text": user_input,
                        "context": history_str,
                    })
                else:
                    result = ExecutionResult.success_result(
                        "CONVERSATION_REPLY", "",
                        {"response": f"Friday a reçu: {user_input}", "mode": "fallback"}
                    )
            except Exception as e:
                logger.error(f"Erreur fast-path conversation: {e}")
                result = ExecutionResult.failure_result("CONVERSATION_ERROR", "", str(e))
        else:
            # Créer le goal en lui passant l'historique dans les métadonnées
            goal = self._goal_manager.create_goal(
                user_input, 
                metadata={"history": history_str}
            )
            # Exécuter via le moteur complet (pour les actions)
            result = self._execution_engine.execute_goal(goal)

        # Historiser
        self._history.append({
            "session_id": self._current_session_id,
            "input": user_input,
            "goal_id": "fast_conv" if intention == "conversation" else "goal",
            "result": result,
        })
        
        # ========== EXTRACTION ASYNCHRONE DE MÉMOIRE ==========
        # Lance un thread fantôme pour extraire les faits sans bloquer la réponse
        threading.Thread(target=self._extract_and_save_memory_async, args=(user_input, result), daemon=True).start()

        return result

    def _load_memory(self) -> str:
        """Charge le contenu de memory.json sous forme de chaîne de caractères."""
        try:
            db_path = os.path.join(os.path.dirname(__file__), "..", "..", "data", "memory.json")
            if not os.path.exists(db_path):
                return ""
            with open(db_path, "r", encoding="utf-8") as f:
                memory = json.load(f)
            if not memory:
                return ""
            
            facts = []
            for k, v in memory.items():
                facts.append(f"- {k.capitalize()} : {v}")
            return "\n".join(facts)
        except Exception as e:
            logger.warning(f"Erreur chargement mémoire : {e}")
            return ""

    def _extract_and_save_memory_async(self, user_input: str, result: ExecutionResult) -> None:
        """Analyse l'échange en arrière-plan et met à jour memory.json."""
        # On ne stocke pas si l'utilisateur demande juste l'heure ou une action simple.
        # On cherche des mots clés forts de préférence.
        text_lower = user_input.lower()
        if not any(k in text_lower for k in ["j'aime", "je préfère", "mon nom", "je m'appelle", "retiens", "souviens-toi", "préféré", "déteste", "mon"]):
            return
            
        try:
            llm = self._execution_engine._planner._llm
            if not llm:
                return
                
            prompt = (
                f"L'utilisateur vient de dire : '{user_input}'.\n"
                f"Extrais uniquement le fait ou la préférence à mémoriser sous la forme d'un JSON simple clé-valeur. "
                f"Exemple: {{\"nom\": \"Mayas\"}} ou {{\"film_prefere\": \"Inception\"}}. "
                f"S'il n'y a rien de pertinent à mémoriser pour le long terme, retourne un JSON vide {{}}.\n"
                f"Ne réponds QUE par le JSON."
            )
            
            response = llm.generate(prompt, temperature=0.0, max_tokens=100)
            
            # Extraire le JSON
            import re
            json_match = re.search(r'\{.*\}', response.replace('\n', ''))
            if json_match:
                new_facts = json.loads(json_match.group(0))
                if new_facts:
                    db_path = os.path.join(os.path.dirname(__file__), "..", "..", "data", "memory.json")
                    memory = {}
                    if os.path.exists(db_path):
                        with open(db_path, "r", encoding="utf-8") as f:
                            memory = json.load(f)
                    
                    memory.update(new_facts)
                    
                    with open(db_path, "w", encoding="utf-8") as f:
                        json.dump(memory, f, indent=4, ensure_ascii=False)
                    logger.info(f"🧠 Nouveau fait mémorisé en arrière-plan : {new_facts}")
                    
        except Exception as e:
            logger.debug(f"Erreur lors de l'extraction de mémoire (asynchrone) : {e}")

    def get_history(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Retourne l'historique des conversations."""
        return self._history[-limit:]

    def clear_history(self) -> None:
        """Efface l'historique."""
        self._history.clear()
        logger.info("Historique effacé")

    def get_last_response(self) -> Optional[str]:
        """Retourne la dernière réponse texte de Friday.

        Utile pour la synthèse vocale après une conversation.
        """
        if not self._history:
            return None

        last = self._history[-1]
        result = last.get("result")
        if result and result.output:
            return result.output.get("response")
        return None
