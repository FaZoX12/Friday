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

DEFAULT_VALID_TOOLS = [
    "mouse", "keyboard", "browser", "internet", "system",
    "ui_control", "telemetry", "diagnostic"
]

# Sites reconnus par l'heuristique de repli pour décider d'ouvrir le
# navigateur sur ce domaine plutôt que de lancer une recherche Google.
KNOWN_SITES = {
    "youtube": "https://www.youtube.com",
    "amazon": "https://www.amazon.fr",
    "github": "https://www.github.com",
    "gmail": "https://mail.google.com",
}

# Applications de messagerie connues (heuristique de repli)
MESSAGING_APPS = {
    "discord": "Discord",
    "whatsapp": "WhatsApp",
    "telegram": "Telegram",
    "teams": "Microsoft Teams",
    "signal": "Signal",
}

# Utilisé uniquement si aucun PromptLoader n'est fourni (mode dégradé).
_FALLBACK_PLANNER_PROMPT = """Tu es le Planner de Friday V2, un agent d'automatisation Windows.
Tu ne contrôles JAMAIS Windows directement. Tu réfléchis et tu décomposes.

Règles:
- Décompose l'objectif en tâches ATOMIQUES et SÉQUENTIELLES (une seule intention par tâche).
- IMPORTANT: Ne lance JAMAIS un navigateur web (Chrome, Edge, Firefox) via l'outil 'system'. Pour toute navigation web (ouvrir une URL, chercher), utilise EXCLUSIVEMENT l'outil 'browser'.
- RECHERCHE WEB : Pour toute requête générale (ex: "carte du Canada", "infos"), utilise tool_name="browser" avec action="search" et query="ta recherche".
- DÉCOMPOSITION : Pour interagir avec un site précis (ex: chercher sur YouTube ou Amazon), tu DOIS générer DEUX tâches : 1) action="open_url" vers l'URL racine, puis 2) action="search_in_page" avec le mot-clé.
- RÈGLE DE FERMETURE: Si on te demande de fermer une appli, prévois DEUX tâches : 1) `browser` avec action="close_browser" 2) `system` avec action="kill_process".
- CONSULTATION SILENCIEUSE: Si l'utilisateur demande de VÉRIFIER ou CONSULTER quelque chose (messages, notifications), n'utilise JAMAIS le navigateur pour chercher comment faire. Ouvre l'application locale concernée (system/launch_program), analyse l'écran (system/analyze_screen), ferme l'appli (system/kill_process), puis rapporte le résultat (conversation). EXCEPTION: pour les emails, ouvre Gmail via browser/open_url.
- N'invente jamais d'outil qui n'est pas dans la liste autorisée.
- Ne donne jamais de coordonnées exactes en pixels.
- L'outil system (launch_program) prend en paramètre "name" (le nom du programme).
- L'outil system (analyze_screen) prend en paramètre "question" (la question à poser au modèle de vision).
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
        # UI / HUD / Clavier virtuel / Télémétrie
        "affiche", "afficher", "masque", "masquer", "cache", "cacher",
        "montre", "montrer", "clavier virtuel", "clavier", "fiche",
        "température", "cpu", "gpu", "stats", "télémétrie",
        "éteins", "éteindre", "redémarre", "arrête",
    ]

    CONVERSATION_KEYWORDS = [
        "bonjour", "bonsoir", "salut", "coucou", "hello",
        "comment ça va", "ça va", "comment vas-tu",
        "merci", "s'il te plaît", "stp", "svp",
        "qui es-tu", "tu t'appelles comment", "présente-toi",
        "quelle heure est-il", "quel jour", "météo",
        "raconte", "explique", "définis", "qu'est-ce que",
        "pourquoi", "comment", "quand", "où", "qui", "quel", "quelle",
        "blague", "citation", "poème", "histoire",
        "au revoir", "à plus", "bonne nuit",
        "parle-moi", "dis-moi", "sais-tu", "connais-tu",
        "informatique", "mcu", "marvel", "star wars", "linux", "windows", "wpa2", "wifi", "sécurité",
        "donne-moi plus de détails", "plus de détails", "approfondis",
        "que sais-tu faire", "que peux-tu faire", "quelles sont tes capacités", "capacités", "compétences"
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

        intention = self._detect_intention(goal.description, goal)
        logger.info(f"Intention détectée: {intention}")

        if intention == "conversation":
            tasks = self._create_conversation_plan(goal)
        else:
            tasks = self._create_action_plan(goal)

        plan = Plan(goal_id=goal.id, tasks=tasks)
        logger.info(f"Plan créé avec {len(tasks)} tâche(s) [{intention}]")
        return plan

    def _detect_intention(self, text: str, goal: Goal = None) -> str:
        """Détecte si la demande est conversationnelle ou actionnelle.
        
        CORRECTION V5 LATENCE: le défaut est maintenant 'conversation' au lieu de
        'action'. Quand aucun mot-clé n'est trouvé, on route vers le LLM
        conversationnel rapide (~0.5s) au lieu du planificateur LLM structuré
        (~4-15s). Ce changement élimine le goulot principal de latence.
        """
        text_lower = text.lower().strip()

        # Si un mot clé explicite d'action est présent → action (priorité)
        for keyword in self.ACTION_KEYWORDS:
            if keyword in text_lower:
                return "action"

        # Si un mot clé explicite de conversation est présent → conversation
        for keyword in self.CONVERSATION_KEYWORDS:
            if keyword in text_lower:
                return "conversation"

        # Pour les phrases courtes avec historique d'action, continuer l'action
        words = text_lower.split()
        if goal and goal.metadata and "history" in goal.metadata and goal.metadata["history"] != "Aucun historique.":
            # Vérifier si l'historique contient des traces d'action
            history_lower = goal.metadata["history"].lower()
            if any(a in history_lower for a in ["browser", "system", "PROGRAM_LAUNCHED", "SEARCH", "screenshot"]):
                logger.info("Historique d'action détecté : on laisse le LLM planifier.")
                return "action"

        # DÉFAUT: conversation (rapide, ~0.5s) plutôt qu'action (lent, ~4-15s)
        return "conversation"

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
        """Essaie d'abord un routage rapide (Fast Routing), puis LLM, puis heuristique."""
        
        # --- FAST ROUTING ---
        text_lower = goal.description.lower().strip()
        if "volume" in text_lower or "son" in text_lower:
            # Bypass complet du LLM pour le volume
            level = 50
            import re
            match = re.search(r"(\d+)", text_lower)
            if match:
                level = int(match.group(1))
            return [
                Task(
                    id=f"task_{uuid.uuid4().hex[:6]}",
                    description=f"Régler le volume à {level}",
                    tool_name="system",
                    tool_params={"action": "volume", "level": level},
                    state=TaskState.READY,
                )
            ]

        # FAST ROUTING: Clavier virtuel (affiche / masque)
        if "clavier" in text_lower:
            if any(w in text_lower for w in ["masque", "cache", "ferme", "enlève", "retire", "désactive"]):
                return [
                    Task(
                        id=f"task_{uuid.uuid4().hex[:6]}",
                        description="Masquer le clavier virtuel",
                        tool_name="system",
                        tool_params={"action": "hide_keyboard"},
                        state=TaskState.READY,
                    )
                ]
            else:
                return [
                    Task(
                        id=f"task_{uuid.uuid4().hex[:6]}",
                        description="Afficher le clavier virtuel",
                        tool_name="system",
                        tool_params={"action": "show_keyboard"},
                        state=TaskState.READY,
                    )
                ]
            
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
        
        history = goal.metadata.get("history", "Aucun historique.")

        return (
            f"{base_prompt}\n\n"
            f"## Historique récent de la conversation (utilise cela pour comprendre le contexte si la demande est incomplète, ex: 'et pour WhatsApp' veut dire de répéter l'action précédente sur WhatsApp)\n"
            f"{history}\n\n"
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
            "## Directives Navigation Web\n"
            "- RECHERCHE WEB : Formule toujours ta requête sous forme de mots-clés optimisés (ne copie pas la question entière de l'utilisateur). Utilise action=\"search\" avec la propriété query.\n"
            "- CULTURE GÉNÉRALE : Utilise ton réseau de neurones (outil conversation) pour les questions d'histoire, du MCU, etc. Ne recherche pas sur le web sauf si demandé explicitement.\n"
            "- NAVIGATION PROFONDE : Tu peux utiliser action=\"click\" (avec \"text\" ou \"selector\"), action=\"scroll\" ou action=\"go_back\" pour interagir avec une page ouverte.\n"
            "- DÉCOMPOSITION : Pour un site précis (YouTube, Amazon), génère DEUX tâches : 1) open_url vers la racine, puis 2) search_in_page.\n"
            "- RÈGLE DE FERMETURE : Pour fermer une appli, génère DEUX tâches : 1) browser/close_browser, 2) system/kill_process.\n"
            "\n"
            "## Directives Consultation Silencieuse\n"
            "- Si l'utilisateur demande de VÉRIFIER/CONSULTER/CHECKER quelque chose (messages, notifications, statut), n'utilise JAMAIS le navigateur pour chercher comment faire.\n"
            "- Ouvre l'application locale (system/launch_program), analyse l'écran (system/analyze_screen avec une question précise), ferme l'appli (system/kill_process), puis rapporte via conversation.\n"
            "- Messages → Discord/WhatsApp/Telegram. Emails → browser/open_url vers https://mail.google.com\n"
            "- L'action analyze_screen prend un paramètre 'question' qui est envoyé au modèle de vision IA.\n"
            "- NETTOYAGE OBLIGATOIRE: toute consultation DOIT se terminer par la fermeture de l'appli ouverte.\n"
            "\n"
            "## Directives de Fermeture de Friday\n"
            "- Si l'utilisateur demande explicitement d'éteindre ou fermer FRIDAY l'assistant (ex: \"ferme-toi\", \"dors\", \"extinction\", \"à demain\"), utilise l'outil `system` avec action=\"shutdown_agent\".\n"
            "\n"
            "## Guide validation_timeout_seconds\n"
            "- Lancer une application: 5 à 8s\n"
            "- Analyser l'écran: 1s\n"
            "- Tuer un processus / fermer navigateur: 1s\n"
            "- Ouvrir une URL: 2 à 3s\n"
            "- Recherche dans une page: 2s\n"
            "- Clic, frappe: 1 à 2s\n"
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

        for i, (raw, task) in enumerate(zip(raw_tasks, built)):
            if task is None:
                continue
            raw_deps = raw.get("dependencies") or []
            task.dependencies = [id_map[str(d)] for d in raw_deps if str(d) in id_map]
            
            # Forcer la séquentialité stricte si aucune dépendance (sécurité)
            if not task.dependencies and i > 0:
                prev_task = built[i-1]
                if prev_task:
                    task.dependencies = [prev_task.id]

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
                validation_timeout_seconds=15.0,  # lancer une app peut prendre plusieurs secondes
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

        # ========== Consultation Silencieuse (messages, notifications) ==========
        consultation_keywords = ["vérifie", "verifie", "consulte", "check", "regarde si", "messages", "notifications"]
        is_consultation = any(kw in description for kw in consultation_keywords)

        if is_consultation:
            # Cas spécial: emails → Gmail (web)
            is_email = any(kw in description for kw in ["email", "mail", "courrier", "gmail"])

            if is_email:
                # Flux Gmail (web)
                open_task = Task(
                    id=f"task_{uuid.uuid4().hex[:6]}",
                    description="Ouvrir Gmail",
                    tool_name="browser",
                    tool_params={"action": "open_url", "url": "https://mail.google.com"},
                    post_delay_seconds=3.0,
                    validation_timeout_seconds=8.0,
                )
                tasks.append(open_task)

                analyze_task = Task(
                    id=f"task_{uuid.uuid4().hex[:6]}",
                    description="Analyser l'écran pour détecter les emails non lus",
                    tool_name="system",
                    tool_params={"action": "analyze_screen", "question": "Y a-t-il des emails non lus sur cette page Gmail ? Combien et de qui ?"},
                    dependencies=[open_task.id],
                    validation_timeout_seconds=1.0,
                )
                tasks.append(analyze_task)

                tasks.append(Task(
                    id=f"task_{uuid.uuid4().hex[:6]}",
                    description="Fermer le navigateur",
                    tool_name="browser",
                    tool_params={"action": "close_browser"},
                    dependencies=[analyze_task.id],
                    validation_timeout_seconds=1.0,
                ))

                tasks.append(Task(
                    id=f"task_{uuid.uuid4().hex[:6]}",
                    description="Rapporter le résultat",
                    tool_name="conversation",
                    tool_params={"text": "Résultat de la vérification des emails", "context": "Tu viens d'analyser Gmail. Résume le nombre d'emails non lus et les expéditeurs."},
                    dependencies=[analyze_task.id],
                    validation_timeout_seconds=1.0,
                    max_retries=0,
                ))
            else:
                # Flux application locale (Discord, WhatsApp, etc.)
                apps_to_check = []
                for app_key, app_display in MESSAGING_APPS.items():
                    if app_key in description:
                        apps_to_check.append(app_display)
                
                # Si aucune application spécifique n'est demandée, on vérifie les principales (Discord, WhatsApp)
                if not apps_to_check:
                    apps_to_check = ["Discord", "WhatsApp", "Telegram", "Gmail"]

                last_analyze_ids = []
                
                for app_name in apps_to_check:
                    if app_name.lower() == "gmail":
                        open_task = Task(
                            id=f"task_{uuid.uuid4().hex[:6]}",
                            description="Ouvrir Gmail",
                            tool_name="browser",
                            tool_params={"action": "open_url", "url": "https://mail.google.com"},
                            post_delay_seconds=3.0,
                            validation_timeout_seconds=15.0,
                            dependencies=last_analyze_ids[-1:] if last_analyze_ids else [],
                            strict_dependencies=False
                        )
                        close_task = Task(
                            id=f"task_{uuid.uuid4().hex[:6]}",
                            description="Fermer Gmail",
                            tool_name="browser",
                            tool_params={"action": "close_browser"},
                            validation_timeout_seconds=1.0,
                            strict_dependencies=False
                        )
                    else:
                        open_task = Task(
                            id=f"task_{uuid.uuid4().hex[:6]}",
                            description=f"Ouvrir {app_name}",
                            tool_name="system",
                            tool_params={"action": "launch_program", "name": app_name},
                            post_delay_seconds=3.0,
                            validation_timeout_seconds=15.0,
                            dependencies=last_analyze_ids[-1:] if last_analyze_ids else [],
                            strict_dependencies=False
                        )
                        close_task = Task(
                            id=f"task_{uuid.uuid4().hex[:6]}",
                            description=f"Fermer {app_name}",
                            tool_name="system",
                            tool_params={"action": "kill_process", "name": app_name},
                            validation_timeout_seconds=1.0,
                            strict_dependencies=False
                        )

                    tasks.append(open_task)

                    analyze_task = Task(
                        id=f"task_{uuid.uuid4().hex[:6]}",
                        description=f"Analyser l'écran de {app_name}",
                        tool_name="system",
                        tool_params={"action": "analyze_screen", "question": f"Y a-t-il des pastilles de messages non lus ou des notifications sur cette interface {app_name} ? Compte-les. TRÈS IMPORTANT: Ne confonds pas une liste de contacts ou d'amis en ligne avec des messages non lus. S'il n'y a pas d'indicateur visuel explicite de notification (pastille rouge, texte en gras), affirme qu'il n'y a aucun message. Vérifie aussi si on est sur un écran de connexion (QR code, login, non connecté) ou si l'application semble introuvable."},
                        dependencies=[open_task.id],
                        validation_timeout_seconds=1.0,
                    )
                    tasks.append(analyze_task)

                    close_task.dependencies = [analyze_task.id]
                    tasks.append(close_task)
                    
                    last_analyze_ids.append(analyze_task.id)

                # Rapport global à la fin
                apps_str = ", ".join(apps_to_check)
                tasks.append(Task(
                    id=f"task_{uuid.uuid4().hex[:6]}",
                    description=f"Rapporter le résultat global pour {apps_str}",
                    tool_name="conversation",
                    tool_params={"text": f"Résultat de la vérification de {apps_str}", "context": f"Tu viens d'analyser {apps_str}. Résume ce que tu as trouvé de façon globale."},
                    dependencies=last_analyze_ids,
                    validation_timeout_seconds=1.0,
                    max_retries=0,
                ))

        # Règle résiliente pour "ferme"
        if "ferme" in description or "quit" in description or "stop" in description:
            # Essayer d'extraire le nom de l'appli (très basique)
            app_name = "chrome"
            for word in ["chrome", "discord", "spotify", "firefox", "edge", "navigateur"]:
                if word in description:
                    app_name = "chrome" if word == "navigateur" else word
                    break
            
            tasks.append(Task(
                id=f"task_{uuid.uuid4().hex[:6]}",
                description="Essayer de fermer la navigation interne de Friday",
                tool_name="browser",
                tool_params={"action": "close_browser"},
            ))
            tasks.append(Task(
                id=f"task_{uuid.uuid4().hex[:6]}",
                description=f"Forcer la fermeture de l'application externe {app_name}",
                tool_name="system",
                tool_params={"action": "kill_process", "name": app_name},
                post_delay_seconds=1.0,
            ))

        # Règle résiliente pour fermeture explicite de l'agent
        if any(w in description for w in ["ferme toi", "éteins toi", "dors", "fini pour aujourd'hui", "extinction"]):
            tasks.append(Task(
                id=f"task_{uuid.uuid4().hex[:6]}",
                description="Arrêter l'assistant Friday",
                tool_name="system",
                tool_params={"action": "shutdown_agent"},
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
        failed_task.retry_count += 1
        
        # Stratégie de fallback robuste (Recovery)
        if failed_task.tool_name == "browser" and failed_task.tool_params.get("action") == "open_url":
            logger.warning("Fallback automatique: URL directe échouée -> bascule sur une recherche web.")
            failed_task.tool_params = {
                "action": "search", 
                "query": failed_task.tool_params.get("url", failed_task.description)
            }
            failed_task.description = f"Recherche alternative pour: {failed_task.description}"
            failed_task.state = TaskState.READY
            return plan

        failed_task.state = TaskState.READY
        return plan
