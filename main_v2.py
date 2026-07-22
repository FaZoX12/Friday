"""Main application entry point for Friday V2 - Version complète."""

import sys
import threading
import time
from pathlib import Path

# Ajouter src/ au path
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from bootstrap.bootstrap_v2 import bootstrap_v2
from ui.customtkinter_window import CustomTkinterWindow


def main() -> None:
    """Bootstrap everything and run the GUI client."""

    # Paths
    base_dir = Path(__file__).resolve().parent
    database_path = base_dir / "data" / "friday.db"
    prompts_dir = base_dir / "prompts"
    plugins_dir = base_dir / "plugins"

    # 1. Bootstrap all components (V2 avec plugins et prompts)
    (
        container,
        conversation_manager,
        runtime,
        confirmation_handler,
        status_provider,
        prompt_loader,
        voice_manager,
        plugin_manager,
    ) = bootstrap_v2(
        database_path=database_path,
        prompts_dir=prompts_dir,
        plugins_dir=plugins_dir,
    )

    # 2. Build the CustomTkinter Window
    window = CustomTkinterWindow(
        conversation=conversation_manager,
        status=status_provider,
        kill_switch=confirmation_handler.emergency_stop,
        title="Friday V2 - Assistant Personnel IA",
    )

    # 3. Configure the GUI Confirmation dialog callback
    def make_gui_confirmation(app: any) -> any:
        from tkinter import messagebox

        def confirm_action(task: any, risk: any) -> bool:
            result_holder = {"allowed": False}
            event = threading.Event()

            def ask_gui() -> None:
                task_desc = getattr(task, "description", str(task))
                ans = messagebox.askyesno(
                    title=f"Alerte de Sécurité ({risk.value.upper()})",
                    message=(
                        f"Friday souhaite exécuter l'action risquée suivante :\n\n"
                        f"\"{task_desc}\"\n\n"
                        f"Niveau de risque : {risk.value.upper()}\n\n"
                        f"Autorisez-vous cette action ?"
                    ),
                )
                result_holder["allowed"] = ans
                event.set()

            app.after(0, ask_gui)
            event.wait()
            return result_holder["allowed"]

        return confirm_action

    # 4. Set the confirm function once the application is loaded
    def inject_confirm_hook() -> None:
        if window._application is not None:
            confirmation_handler.set_confirm_fn(
                make_gui_confirmation(window._application)
            )
            window._append_log("✅ Security Manager initialisé avec confirmation GUI")

    window._schedule(inject_confirm_hook)

    # 5. Load system prompt info
    def show_prompts_info() -> None:
        try:
            prompts = prompt_loader.list_prompts()
            window._append_log(f"📋 Prompts disponibles: {', '.join(prompts)}")
        except Exception as e:
            window._append_log(f"ℹ️ Info prompts: {e}")

    window._schedule(show_prompts_info)

    # 6. Show plugins info
    def show_plugins_info() -> None:
        plugins = plugin_manager.list_plugins()
        if plugins:
            window._append_log(f"🔌 Plugins chargés: {len(plugins)}")
            for p in plugins:
                window._append_log(f"   • {p.name} v{p.version}")
        else:
            window._append_log("🔌 Aucun plugin chargé (dossier plugins/ vide)")

    window._schedule(show_plugins_info)

    # 7. Background Voice Loop (transcription & response)
    stop_voice_event = threading.Event()

    def voice_listener_loop() -> None:
        time.sleep(2.0)

        while not stop_voice_event.is_set():
            if status_provider.status().runtime_state == "idle":
                status_provider.set_listening(True)
                try:
                    transcript = voice_manager.listen_once()
                except Exception:
                    transcript = None
                status_provider.set_listening(False)

                if transcript is not None and transcript.text.strip():
                    text = transcript.text.strip()
                    window._schedule(
                        lambda t=text: window._append_history("Vous (Voix)", t)
                    )
                    window._schedule(
                        lambda: window._append_log("🎤 Ordre vocal capturé")
                    )

                    def run_v_conv(query: str) -> None:
                        try:
                            outcome = conversation_manager.submit(query)
                            res = outcome
                            code = (
                                "NO_RESULT"
                                if res is None
                                else res.code
                            )

                            window._schedule(
                                lambda: window._append_history(
                                    "Friday", f"{('✅' if res.success else '❌')} {code}"
                                )
                            )

                            if res.success:
                                voice_manager.speak("Tâche accomplie avec succès.")
                            else:
                                voice_manager.speak(f"Échec de la tâche. Code : {code}.")
                        except Exception as err:
                            window._schedule(
                                lambda e=err: window._append_log(
                                    f"❌ Erreur vocale : {type(e).__name__}: {e}"
                                )
                            )

                    threading.Thread(
                        target=run_v_conv,
                        args=(text,),
                        name="friday-voice-worker",
                        daemon=True,
                    ).start()

            time.sleep(0.5)

    voice_thread = threading.Thread(
        target=voice_listener_loop,
        name="friday-voice-listener",
        daemon=True,
    )
    voice_thread.start()

    # 8. Run GUI loop
    try:
        window.run()
    finally:
        stop_voice_event.set()
        voice_thread.join(timeout=1.0)

        # Shutdown plugins
        for name in list(plugin_manager._plugins.keys()):
            plugin_manager.unload(name)

        print("👋 Friday V2 arrêté proprement")


if __name__ == "__main__":
    main()
