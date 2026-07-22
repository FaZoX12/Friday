"""CustomTkinter Window - Interface graphique de Friday V2."""

import logging
import threading
from typing import Any, Callable, List, Optional

import customtkinter as ctk

from ..agent.interfaces import ExecutionResult
from ..core.status import StatusProvider, SystemStatus

logger = logging.getLogger(__name__)

# Configuration du thème
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class CustomTkinterWindow:
    """Interface graphique principale de Friday V2.

    Responsabilité unique : afficher l'interface et recevoir les inputs.
    Ne contient aucune logique métier.
    """

    def __init__(
        self,
        conversation: Any,  # ConversationManager
        status: StatusProvider,
        kill_switch: Callable[[], None],
        title: str = "Friday V2",
    ) -> None:
        self._conversation = conversation
        self._status = status
        self._kill_switch = kill_switch
        self._title = title

        self._application: Optional[ctk.CTk] = None
        self._scheduled_tasks: List[Callable[[], None]] = []
        self._history_items: List[str] = []
        self._log_items: List[str] = []

        self._build_ui()

    def _build_ui(self) -> None:
        """Construit l'interface utilisateur."""
        self._app = ctk.CTk()
        self._application = self._app
        self._app.title(self._title)
        self._app.geometry("900x700")
        self._app.minsize(800, 600)

        # Grid layout
        self._app.grid_columnconfigure(0, weight=1)
        self._app.grid_rowconfigure(0, weight=0)  # Header
        self._app.grid_rowconfigure(1, weight=1)  # Content
        self._app.grid_rowconfigure(2, weight=0)  # Input
        self._app.grid_rowconfigure(3, weight=0)  # Status

        # Header
        self._header = ctk.CTkFrame(self._app, height=50)
        self._header.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 5))
        self._header.grid_propagate(False)

        self._title_label = ctk.CTkLabel(
            self._header, 
            text="🤖 Friday V2 - Assistant Personnel IA",
            font=ctk.CTkFont(size=18, weight="bold"),
        )
        self._title_label.pack(side="left", padx=10, pady=5)

        self._status_indicator = ctk.CTkLabel(
            self._header,
            text="● En ligne",
            font=ctk.CTkFont(size=12),
            text_color="green",
        )
        self._status_indicator.pack(side="right", padx=10, pady=5)

        # Content area (History + Logs)
        self._content = ctk.CTkTabview(self._app)
        self._content.grid(row=1, column=0, sticky="nsew", padx=10, pady=5)

        # Tab Historique
        self._tab_history = self._content.add("Historique")
        self._tab_history.grid_columnconfigure(0, weight=1)
        self._tab_history.grid_rowconfigure(0, weight=1)

        self._history_text = ctk.CTkTextbox(
            self._tab_history,
            wrap="word",
            font=ctk.CTkFont(size=13),
        )
        self._history_text.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        self._history_text.configure(state="disabled")

        # Tab Logs
        self._tab_logs = self._content.add("Logs Système")
        self._tab_logs.grid_columnconfigure(0, weight=1)
        self._tab_logs.grid_rowconfigure(0, weight=1)

        self._logs_text = ctk.CTkTextbox(
            self._tab_logs,
            wrap="word",
            font=ctk.CTkFont(family="Consolas", size=11),
            text_color="gray",
        )
        self._logs_text.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        self._logs_text.configure(state="disabled")

        # Input area
        self._input_frame = ctk.CTkFrame(self._app)
        self._input_frame.grid(row=2, column=0, sticky="ew", padx=10, pady=5)
        self._input_frame.grid_columnconfigure(0, weight=1)

        self._input_field = ctk.CTkEntry(
            self._input_frame,
            placeholder_text="Écris ton ordre ici...",
            font=ctk.CTkFont(size=14),
            height=40,
        )
        self._input_field.grid(row=0, column=0, sticky="ew", padx=(5, 5), pady=5)
        self._input_field.bind("<Return>", self._on_send)

        self._send_button = ctk.CTkButton(
            self._input_frame,
            text="Envoyer",
            width=100,
            command=self._on_send,
        )
        self._send_button.grid(row=0, column=1, padx=(0, 5), pady=5)

        self._voice_button = ctk.CTkButton(
            self._input_frame,
            text="🎤 Voix",
            width=100,
            command=self._on_voice,
        )
        self._voice_button.grid(row=0, column=2, padx=(0, 5), pady=5)

        # Status bar
        self._status_bar = ctk.CTkFrame(self._app, height=30)
        self._status_bar.grid(row=3, column=0, sticky="ew", padx=10, pady=(5, 10))
        self._status_bar.grid_propagate(False)

        self._status_label = ctk.CTkLabel(
            self._status_bar,
            text="Prêt",
            font=ctk.CTkFont(size=11),
        )
        self._status_label.pack(side="left", padx=10)

        self._kill_button = ctk.CTkButton(
            self._status_bar,
            text="🛑 Arrêt d'urgence",
            width=130,
            height=25,
            fg_color="red",
            hover_color="darkred",
            command=self._on_kill,
        )
        self._kill_button.pack(side="right", padx=10, pady=2)

        # Start status update loop
        self._update_status()

    def _on_send(self, event: Any = None) -> None:
        """Gère l'envoi d'un message texte."""
        text = self._input_field.get().strip()
        if not text:
            return

        self._input_field.delete(0, "end")
        self._append_history("Vous", text)
        self._append_log(f"Commande reçue: {text}")

        # Exécuter dans un thread séparé pour ne pas bloquer la GUI
        def execute() -> None:
            try:
                self._status.set_system_status(SystemStatus.PROCESSING)
                self._schedule(lambda: self._status_label.configure(text="🔄 Traitement..."))

                result = self._conversation.submit(text)

                self._schedule(lambda: self._handle_result(result))

            except Exception as e:
                logger.exception("Erreur exécution")
                self._schedule(lambda: self._append_log(f"Erreur: {e}"))
            finally:
                self._status.set_system_status(SystemStatus.IDLE)
                self._schedule(lambda: self._status_label.configure(text="Prêt"))

        threading.Thread(target=execute, daemon=True).start()

    def _on_voice(self) -> None:
        """Gère l'activation de la voix."""
        self._append_log("🎤 Mode vocal activé (utilisez le main.py pour le vocal continu)")

    def _on_kill(self) -> None:
        """Arrêt d'urgence."""
        self._append_log("🛑 Arrêt d'urgence activé!")
        self._kill_switch()

    def _handle_result(self, result: ExecutionResult) -> None:
        """Affiche le résultat d'une exécution."""
        code = result.code
        success = "✅" if result.success else "❌"

        self._append_history("Friday", f"{success} {code}")

        if result.error:
            self._append_log(f"Erreur: {result.error}")

        self._append_log(f"Résultat: {code} (succès={result.success})")

    def _append_history(self, sender: str, message: str) -> None:
        """Ajoute une entrée à l'historique."""
        self._history_text.configure(state="normal")
        timestamp = __import__('time').strftime('%H:%M:%S')

        if sender == "Vous":
            prefix = f"[{timestamp}] 👤 {sender}: "
            color = "#4FC3F7"
        elif sender == "Vous (Voix)":
            prefix = f"[{timestamp}] 🎤 {sender}: "
            color = "#81D4FA"
        else:
            prefix = f"[{timestamp}] 🤖 {sender}: "
            color = "#A5D6A7"

        self._history_text.insert("end", prefix, sender)
        self._history_text.insert("end", f"{message}\n\n")
        self._history_text.tag_config(sender, foreground=color)
        self._history_text.see("end")
        self._history_text.configure(state="disabled")

    def _append_log(self, message: str) -> None:
        """Ajoute une entrée aux logs."""
        self._logs_text.configure(state="normal")
        timestamp = __import__('time').strftime('%H:%M:%S')
        self._logs_text.insert("end", f"[{timestamp}] {message}\n")
        self._logs_text.see("end")
        self._logs_text.configure(state="disabled")

    def _update_status(self) -> None:
        """Met à jour le statut périodiquement."""
        try:
            status = self._status.status()

            if status.is_listening:
                self._status_indicator.configure(text="● Écoute", text_color="orange")
            elif status.system_status == "processing":
                self._status_indicator.configure(text="● Traitement", text_color="yellow")
            elif status.system_status == "error":
                self._status_indicator.configure(text="● Erreur", text_color="red")
            else:
                self._status_indicator.configure(text="● En ligne", text_color="green")

            # Exécuter les tâches planifiées
            self._process_scheduled()

        except Exception as e:
            logger.debug(f"Erreur update status: {e}")

        # Planifier prochaine mise à jour
        if self._application:
            self._application.after(500, self._update_status)

    def _schedule(self, task: Callable[[], None]) -> None:
        """Planifie une tâche pour exécution thread-safe."""
        self._scheduled_tasks.append(task)

    def _process_scheduled(self) -> None:
        """Exécute les tâches planifiées."""
        tasks = self._scheduled_tasks[:]
        self._scheduled_tasks.clear()

        for task in tasks:
            try:
                task()
            except Exception as e:
                logger.error(f"Erreur tâche planifiée: {e}")

    def run(self) -> None:
        """Lance la boucle principale GUI."""
        logger.info("Démarrage interface graphique")
        self._app.mainloop()

    def stop(self) -> None:
        """Arrête l'interface."""
        if self._application:
            self._application.quit()
