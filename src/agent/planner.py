"""Planner — Décompose un objectif en plan d'actions.

Responsabilité unique: réfléchir et planifier.
Ne contrôle jamais Windows.
"""

import logging
import re
import uuid
from typing import Any, Dict, List, Optional

from .interfaces import Goal, Plan, Task, TaskState, LLMProvider

logger = logging.getLogger(__name__)


class TaskPlanner:
    """Transforme un Goal en Plan composé de Tasks.

    Distingue deux modes:
    - CONVERSATION: salutations, questions générales, demandes d'information
    - ACTION: ordres de contrôle PC, ouverture d'apps, recherche web, etc.
    """

    # Mots-clés qui indiquent une intention d'action physique
    ACTION_KEYWORDS = [
        "ouvre", "ouvrir", "lance", "lancer", "ferme", "fermer",
        "clique", "cliquer", "tape", "taper", "écris", "écrire",
        "navigue", "recherche sur google", "cherche sur youtube",
        "télécharge", "installe", "désinstalle", "supprime",
        "déplace", "copie", "renomme", "crée un fichier",
        "volume", "mute", "screenshot", "capture",
        "discord", "spotify", "chrome", "firefox", "edge",
        "word", "excel", "powerpoint", "notepad",
        "va sur", "visite", "ouvre le site",
    ]

    # Mots-clés qui indiquent une conversation pure
    CONVERSATION_KEYWORDS = [
        "bonjour", "bonsoir", "salut", "coucou", "hello",
        "comment ça va", "ça va", "comment vas-tu",
        "merci", "s'il te plaît", "stp", "svp",
        "qui es-tu", "tu t'appelles comment", "présente-toi",
        "quelle heure est-il", "quel jour", "météo",
        "raconte", "explique", "définis", "qu'est-ce que",
        "pourquoi", "comment", "quand", "où",
        "blague", "citation", "poème", "histoire",
        "au revoir", "à plus", "bonne nuit",
    ]

    def __init__(self, llm_provider: LLMProvider) -> None:
        self._llm = llm_provider

    def create_plan(self, goal: Goal, context: Dict[str, Any] | None = None) -> Plan:
        """Crée un plan à partir d'un objectif.

        Détecte d'abord l'intention: conversation ou action.
        """
        logger.info(f"Analyse de l'intention pour: {goal.description}")

        intention = self._detect_intention(goal.description)
        logger.info(f"Intention détectée: {intention}")

        if intention == "conversation":
            tasks = self._create_conversation_plan(goal)
        else:
            tasks = self._create_action_plan(goal)

        plan = Plan(goal_id=goal.id, tasks=tasks)
        logger.info(f"Plan créé avec {len(tasks)} tâche(s) [{intention}]")
        return plan

    def _detect_intention(self, text: str) -> str:
        """Détecte si la demande est conversationnelle ou actionnelle.

        Returns:
            'conversation' ou 'action'
        """
        text_lower = text.lower().strip()

        # Vérifier les mots-clés de conversation
        for keyword in self.CONVERSATION_KEYWORDS:
            if keyword in text_lower:
                # Mais vérifier qu'il n'y a pas aussi un ordre d'action
                has_action = any(a in text_lower for a in self.ACTION_KEYWORDS)
                if not has_action:
                    return "conversation"

        # Vérifier les mots-clés d'action
        for keyword in self.ACTION_KEYWORDS:
            if keyword in text_lower:
                return "action"

        # Heuristique: phrases courtes (moins de 4 mots) = probablement conversation
        words = text_lower.split()
        if len(words) <= 4 and not any(a in text_lower for a in self.ACTION_KEYWORDS):
            return "conversation"

        # Par défaut: action (prudent)
        return "action"

    def _create_conversation_plan(self, goal: Goal) -> List[Task]:
        """Crée un plan de conversation pure.

        Une seule tâche: générer une réponse texte.
        AUCUN outil physique n'est utilisé.
        """
        return [
            Task(
                id=f"conv_{uuid.uuid4().hex[:6]}",
                description=f"Répondre à: {goal.description}",
                state=TaskState.READY,
                tool_name="conversation",
                tool_params={"text": goal.description, "context": ""},
                timeout_seconds=10.0,
                max_retries=0,
            )
        ]

    def _create_action_plan(self, goal: Goal) -> List[Task]:
        """Crée un plan d'action physique.

        Version simplifiée — dans la V2 complète, le LLM génère le plan.
        """
        description = goal.description.lower()
        tasks: List[Task] = []

        if "discord" in description:
            tasks.append(Task(
                id=f"task_{uuid.uuid4().hex[:6]}",
                description="Vérifier si Discord est ouvert",
                tool_name="system",
                tool_params={"action": "list_windows"},
            ))
            tasks.append(Task(
                id=f"task_{uuid.uuid4().hex[:6]}",
                description="Ouvrir Discord si nécessaire",
                tool_name="system",
                tool_params={"action": "launch_program", "name": "Discord"},
                dependencies=[tasks[-1].id],
            ))

        if "recherche" in description or "cherche" in description or "google" in description:
            tasks.append(Task(
                id=f"task_{uuid.uuid4().hex[:6]}",
                description="Effectuer la recherche demandée",
                tool_name="internet",
                tool_params={"action": "search", "query": goal.description},
            ))

        if "navigue" in description or "va sur" in description or "ouvre le site" in description:
            tasks.append(Task(
                id=f"task_{uuid.uuid4().hex[:6]}",
                description="Ouvrir le navigateur",
                tool_name="browser",
                tool_params={"action": "open_url", "url": self._extract_url(goal.description)},
            ))

        if "volume" in description or "son" in description:
            tasks.append(Task(
                id=f"task_{uuid.uuid4().hex[:6]}",
                description="Régler le volume",
                tool_name="system",
                tool_params={"action": "volume", "level": 50},
            ))

        # Si aucune tâche spécifique n'a été identifiée
        if not tasks:
            tasks.append(Task(
                id=f"task_{uuid.uuid4().hex[:6]}",
                description=f"Exécuter: {goal.description}",
                tool_name="system",
                tool_params={"action": "launch_program", "name": "notepad"},
            ))

        if tasks:
            tasks[0].state = TaskState.READY

        return tasks

    def _extract_url(self, text: str) -> str:
        """Extrait une URL d'un texte."""
        import re
        urls = re.findall(r'https?://[^\s<>"{}|\^`[\]]+', text)
        if urls:
            return urls[0]
        # Chercher un nom de domaine simple
        words = text.split()
        for word in words:
            if "." in word and not word.endswith("."):
                if not word.startswith("http"):
                    return f"https://{word}"
                return word
        return "https://www.google.com"

    def replan(self, plan: Plan, failed_task: Task, error: str) -> Plan:
        """Recrée un plan après l'échec d'une tâche."""
        logger.warning(f"Replanification après échec de {failed_task.id}: {error}")
        failed_task.state = TaskState.READY
        failed_task.retry_count += 1
        return plan
