"""Planner — Décompose un objectif en plan d'actions.

Responsabilité unique: réfléchir et planifier.
Ne contrôle jamais Windows.

CORRECTION v2.1: le planner utilise maintenant réellement le LLM (via
prompts/planner.md) pour décomposer une action en tâches séquentielles,
au lieu de choisir un outil par simple pattern-matching de mots-clés.
L'ancien comportement (100% mots-clés, fallback "notepad" en dur) est
conservé comme filet de sécurité si le LLM est indisponible ou renvoie
une réponse invalide — mais n'est plus le chemin principal.

CORRECTION v2.2: le filet de sécurité heuristique et le prompt LLM ne
décomposent plus "cherche X sur YouTube" en une recherche Google générique.
Ils utilisent désormais `browser` + action=search_in_page (barre de
recherche du site déjà ouvert) au lieu de action=search (Google). Voir
tools/browser_tool.py pour l'implémentation DOM correspondante.

CORRECTION v2.4: le planner peut désormais fixer `validation_timeout_seconds`
par tâche — plus long pour une action qui met du temps à produire un effet
visible (ex: lancer une application), court pour une action quasi instantanée
(ex: un clic). Voir execution_engine.py::_wait_and_validate pour l'attente
de stabilisation correspondante.
"""

import logging
import re
import uuid
from typing import Any, Dict, List, Optional

from .interfaces import Goal, Plan, Task, TaskState, LLMProvider

logger = logging.getLogger(__name__)

DEFAULT_VALID_TOOLS = ["mouse", "keyboard", "browser", "internet", "system"]

# Sites reconnus par l'heuristique de repli pour décider d'ouvrir le
# navigateur sur ce domaine plutôt que de lancer une recherche Google.
KNOWN_SITES = {
    "youtube": "https://www.youtube.com",
    "amazon": "https://www.amazon.fr",
    "github": "https://www.github.com",
    "gmail": "https://mail.google.com",
}

# Utilisé uniquement si aucun PromptLoader n'est fourni (mode dégradé).
_FALLBACK_PLANNER_PROMPT = """Tu es le Planner de Friday V2, un agent d'automatisation Windows.
Tu ne contrôles JAMAIS Windows directement. Tu réfléchis et tu décomposes.

Règles:
- Décompose l'objectif en tâches ATOMIQUES et SÉQUENTIELLES (une seule intention par tâche).
- Pour ouvrir une application puis interagir dedans, prévois un délai (post_delay_seconds)
  après le lancement pour laisser le temps à la fenêtre de s'ouvrir avant l'étape suivante.
- IMPORTANT: pour rechercher un terme DANS un site déjà ouvert (YouTube, Amazon...),
  utilise tool_name="browser" avec action="search_in_page" (jamais une URL Google
  construite à la main). N'utilise action="search" (Google générique) que si aucun
  site précis n'a été demandé.
- N'invente jamais d'outil qui n'est pas dans la liste autorisée.
- Ne donne jamais de coordonnées exactes en pixels.
- Réponds UNIQUEMENT avec un JSON valide, sans texte autour.
"""


class TaskPlanner:
    """Transforme un Goal en Plan composé de Tasks.

    Distingue deux modes:
    - CONVERSATION: salutations, questions générales, demandes d'information
    - ACTION: ordres de contrôle PC, ouverture d'apps, recherche web, etc.
    """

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

    def __init__(
        self,
        llm_provider: Optional[LLMProvider] = None,
        prompt_loader: Optional[Any] = None,
        valid_tool_names: Optional[List[str]] = None,
    ) -> None:
        self._llm = llm_provider
        self._prompt_loader = prompt_loader
        self._valid_tool_names = valid_tool_names or list(DEFAULT_VALID_TOOLS)

        if self._llm is None:
            logger.warning(
                "⚠️ TaskPlanner initialisé SANS llm_provider — "
                "planification en mode dégradé (mots-clés uniquement)"
            )

    def create_plan(self, goal: Goal, context: Dict[str, Any] | None = None) -> Plan:
        """Crée un plan à partir d'un objectif."""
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
        """Détecte si la demande est conversationnelle ou actionnelle."""
        text_lower = text.lower().strip()

        for keyword in self.CONVERSATION_KEYWORDS:
            if keyword in text_lower:
                has_action = any(a in text_lower for a in self.ACTION_KEYWORDS)
                if not has_action:
                    return "conversation"

        for keyword in self.ACTION_KEYWORDS:
            if keyword in text_lower:
                return "action"

        words = text_lower.split()
        if len(words) <= 4 and not any(a in text_lower for a in self.ACTION_KEYWORDS):
            return "conversation"

        return "action"

    def _create_conversation_plan(self, goal: Goal) -> List[Task]:
        """Une seule tâche: générer une réponse texte. Aucun outil physique."""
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

    # ------------------------------------------------------------------
    # ACTION — chemin principal: planification via LLM
    # ------------------------------------------------------------------

    def _create_action_plan(self, goal: Goal) -> List[Task]:
        """Essaie d'abord le LLM. Retombe sur l'heuristique sinon."""
        if self._llm is not None:
            try:
                llm_tasks = self._create_llm_action_plan(goal)
                if llm_tasks:
                    return llm_tasks
                logger.warning("Plan LLM vide ou invalide — fallback heuristique")
            except Exception as e:
                logger.error(f"Échec planification LLM ({e}) — fallback heuristique")

        return self._create_heuristic_action_plan(goal)

    def _build_planner_prompt(self, goal: Goal) -> str:
        """Construit le prompt envoyé au LLM pour la planification."""
        if self._prompt_loader is not None:
            try:
                base_prompt = self._prompt_loader.get("planner")
            except KeyError:
                base_prompt = _FALLBACK_PLANNER_PROMPT
        else:
            base_prompt = _FALLBACK_PLANNER_PROMPT

        tools_desc = ", ".join(self._valid_tool_names)

        return (
            f"{base_prompt}\n\n"
            f"## Objectif utilisateur\n{goal.description}\n\n"
            f"## Outils autorisés (n'en utilise aucun autre)\n{tools_desc}\n\n"
            f"## Format de sortie EXACT (JSON uniquement, aucun texte autour)\n"
            "{\n"
            '  "tasks": [\n'
            "    {\n"
            '      "id": "t1",\n'
            '      "description": "description courte de la tâche",\n'
            '      "tool_name": "un des outils autorisés",\n'
            '      "tool_params": {},\n'
            '      "dependencies": [],\n'
            '      "priority": 0,\n'
            '      "post_delay_seconds": 0,\n'
            '      "validation_timeout_seconds": 2\n'
            "    }\n"
            "  ],\n"
            '  "reasoning": "explication courte du plan"\n'
            "}\n"
            "\n"
            "## Guide pour validation_timeout_seconds\n"
            "- Lancer une application (system/launch_program): 5 à 8 secondes "
            "(le temps qu'une fenêtre s'affiche varie beaucoup selon la machine)\n"
            "- Ouvrir une URL (browser/open_url): 2 à 3 secondes\n"
            "- Rechercher dans une page (browser/search_in_page): 2 secondes\n"
            "- Clic, frappe clavier: 1 à 2 secondes (défaut raisonnable)\n"
        )

    def _create_llm_action_plan(self, goal: Goal) -> Optional[List[Task]]:
        """Demande au LLM de décomposer l'objectif, puis construit les Tasks."""
        prompt = self._build_planner_prompt(goal)

        schema = {
            "tasks": [
                {
                    "id": "string",
                    "description": "string",
                    "tool_name": "string",
                    "tool_params": {},
                    "dependencies": ["string"],
                    "priority": 0,
                    "post_delay_seconds": 0,
                    "validation_timeout_seconds": 2,
                }
            ],
            "reasoning": "string",
        }

        data = self._llm.generate_structured(prompt, schema, temperature=0.1)

        if not isinstance(data, dict) or "error" in data:
            logger.warning(f"Réponse LLM de planification invalide: {data}")
            return None

        raw_tasks = data.get("tasks") or []
        if not raw_tasks:
            return None

        built: List[Optional[Task]] = []
        id_map: Dict[str, str] = {}

        for i, raw in enumerate(raw_tasks):
            tool_name = raw.get("tool_name")
            if tool_name not in self._valid_tool_names:
                logger.warning(
                    f"Outil '{tool_name}' proposé par le LLM non autorisé — tâche ignorée"
                )
                built.append(None)
                continue

            new_id = f"task_{uuid.uuid4().hex[:6]}"
            raw_id = str(raw.get("id", i))
            id_map[raw_id] = new_id

            try:
                post_delay = float(raw.get("post_delay_seconds", 0) or 0)
            except (TypeError, ValueError):
                post_delay = 0.0

            try:
                validation_timeout = float(raw.get("validation_timeout_seconds", 2) or 2)
            except (TypeError, ValueError):
                validation_timeout = 2.0
            # Garde-fou: une valeur hallucinée ne doit jamais geler l'agent
            validation_timeout = max(0.5, min(validation_timeout, 12.0))

            try:
                priority = int(raw.get("priority", 0) or 0)
            except (TypeError, ValueError):
                priority = 0

            task = Task(
                id=new_id,
                description=str(raw.get("description") or goal.description),
                tool_name=tool_name,
                tool_params=raw.get("tool_params") or {},
                priority=priority,
                post_delay_seconds=max(0.0, post_delay),
                validation_timeout_seconds=validation_timeout,
            )
            built.append(task)

        for raw, task in zip(raw_tasks, built):
            if task is None:
                continue
            raw_deps = raw.get("dependencies") or []
            task.dependencies = [id_map[d] for d in raw_deps if d in id_map]
            if not task.dependencies:
                task.state = TaskState.READY

        tasks = [t for t in built if t is not None]
        return tasks or None

    # ------------------------------------------------------------------
    # ACTION — filet de sécurité: heuristique par mots-clés (ancien code)
    # ------------------------------------------------------------------

    def _create_heuristic_action_plan(self, goal: Goal) -> List[Task]:
        """Plan d'action simplifié par mots-clés (secours si LLM indisponible)."""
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
                post_delay_seconds=2.0,
                validation_timeout_seconds=6.0,  # lancer une app peut prendre plusieurs secondes
            ))

        # ========== CORRECTION v2.2: site connu -> open_url + search_in_page ==========
        site_match = next((site for site in KNOWN_SITES if site in description), None)
        browser_hint = any(k in description for k in ("chrome", "navigateur", "firefox", "edge"))

        if site_match or browser_hint:
            url = KNOWN_SITES.get(site_match, self._extract_url(goal.description) or "https://www.google.com")
            open_task = Task(
                id=f"task_{uuid.uuid4().hex[:6]}",
                description=f"Ouvrir {site_match or 'le navigateur'}",
                tool_name="browser",
                tool_params={"action": "open_url", "url": url},
                post_delay_seconds=1.5,
            )
            tasks.append(open_task)

            query = self._extract_search_query(goal.description)
            if query:
                tasks.append(Task(
                    id=f"task_{uuid.uuid4().hex[:6]}",
                    description=f"Rechercher '{query}' dans la page",
                    tool_name="browser",
                    tool_params={"action": "search_in_page", "query": query},
                    dependencies=[open_task.id],
                    post_delay_seconds=1.0,
                ))

        elif "recherche" in description or "cherche" in description or "google" in description:
            tasks.append(Task(
                id=f"task_{uuid.uuid4().hex[:6]}",
                description="Effectuer la recherche demandée",
                tool_name="internet",
                tool_params={"action": "search", "query": goal.description},
            ))

        if "volume" in description or "son" in description:
            tasks.append(Task(
                id=f"task_{uuid.uuid4().hex[:6]}",
                description="Régler le volume",
                tool_name="system",
                tool_params={"action": "volume", "level": 50},
            ))

        if not tasks:
            logger.warning(
                f"Aucune règle heuristique ne correspond à: '{goal.description}' — "
                f"repli en conversation pour éviter une action non désirée"
            )
            return [
                Task(
                    id=f"conv_{uuid.uuid4().hex[:6]}",
                    description=f"Signaler l'incompréhension: {goal.description}",
                    state=TaskState.READY,
                    tool_name="conversation",
                    tool_params={
                        "text": goal.description,
                        "context": (
                            "L'utilisateur a demandé une action que tu n'as pas pu "
                            "planifier avec certitude. Demande-lui de préciser sa "
                            "demande plutôt que d'agir au hasard."
                        ),
                    },
                    max_retries=0,
                )
            ]

        tasks[0].state = TaskState.READY
        return tasks

    def _extract_search_query(self, text: str) -> Optional[str]:
        """Extrait grossièrement la requête de recherche d'une phrase.

        Ex: "cherche Squeezie sur YouTube" -> "Squeezie"
        Best-effort: utilisé uniquement par le filet de sécurité heuristique,
        le LLM fait un travail bien plus fin en temps normal.
        """
        match = re.search(
            r"(?:cherche|recherche|tape|écris)\s+(.+?)(?:\s+sur\s+\w+)?$",
            text, re.IGNORECASE,
        )
        if match:
            query = match.group(1).strip(" .,!?")
            for site in KNOWN_SITES:
                if query.lower().endswith(site):
                    query = query[: -len(site)].strip()
            return query or None
        return None

    def _extract_url(self, text: str) -> str:
        """Extrait une URL d'un texte."""
        urls = re.findall(r'https?://[^\s<>"{}|\^`[\]]+', text)
        if urls:
            return urls[0]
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
