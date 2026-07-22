"""Main application entry point for Friday V2.

Lance depuis la racine du projet (dossier parent de src/).
Charge les variables d'environnement AVANT tout import métier.
"""

import sys
from pathlib import Path

# ========== CHARGEMENT .ENV AU TOUT DÉBUT ==========
# Doit être fait AVANT tout import qui utilise les variables d'env
base_dir = Path(__file__).resolve().parent
dotenv_path = base_dir / ".env"

try:
    from dotenv import load_dotenv
    if dotenv_path.exists():
        load_dotenv(dotenv_path, override=True)
        print(f"✅ Configuration chargée depuis {dotenv_path}")
    else:
        load_dotenv(override=True)  # Cherche .env dans le dossier courant
        print("⚠️  Fichier .env non trouvé à la racine. Utilisation des variables système.")
except ImportError:
    print("⚠️  python-dotenv non installé. pip install python-dotenv")

# Vérifier que la clé API est présente
import os
api_key = os.getenv("FRIDAY_LLM_API_KEY", "")
if not api_key:
    print("❌ ERREUR: FRIDAY_LLM_API_KEY non définie.")
    print("   Crée un fichier .env à la racine avec:")
    print("   FRIDAY_LLM_API_KEY=sk-or-v1-ta-cle-api-openrouter")
    print("   Obtenir une clé: https://openrouter.ai/keys")
    sys.exit(1)
else:
    # Masquer la clé dans les logs
    masked = api_key[:10] + "..." + api_key[-4:] if len(api_key) > 14 else "***"
    print(f"✅ Clé API OpenRouter détectée: {masked}")

# ========== IMPORTS MÉTIERS (après load_dotenv) ==========
import threading
import time

from src.bootstrap.bootstrap_v2 import bootstrap_v2
from src.ui.customtkinter_window import CustomTkinterWindow


def main() -> None:
    """Bootstrap everything and run the GUI client."""

    # Paths
    database_path = base_dir / "data" / "friday.db"
    prompts_dir = base_dir / "prompts"
    plugins_dir = base_dir / "plugins"

    # 1. Bootstrap all components
    try:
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
    except Exception as e:
        print(f"❌ Erreur bootstrap: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    # 2. Build the CustomTkinter Window
    window = CustomTkinterWindow(
        conversation=conversation_manager,
        status=status_provider,
        kill_switch=confirmation_handler.emergency_stop,
        title="Friday V2 — Assistant Personnel IA",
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

    # 7. Background Voice Loop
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

                            # ========== EXTRACTION DÉFENSIVE DU TEXTE ==========
                            response_text = None
                            code = (
                                "NO_RESULT"
                                if res is None
                                else getattr(res, "code", "UNKNOWN")
                            )

                            # 1. Chercher dans res.output (format attendu)
                            if hasattr(res, "output") and res.output:
                                if isinstance(res.output, dict):
                                    response_text = (
                                        res.output.get("response")
                                        or res.output.get("text")
                                        or res.output.get("message")
                                        or res.output.get("content")
                                    )
                                elif isinstance(res.output, str):
                                    response_text = res.output

                            # 2. Fallback sur res.result
                            if not response_text and hasattr(res, "result") and isinstance(res.result, str):
                                response_text = res.result

                            # 3. Fallback sur res.error (erreur "soft" avec message)
                            if not response_text and hasattr(res, "error") and res.error:
                                if isinstance(res.error, dict):
                                    response_text = res.error.get("response") or res.error.get("error")
                                elif isinstance(res.error, str):
                                    response_text = f"Désolé, une erreur est survenue : {res.error}"

                            # ========== SI TEXTE TROUVÉ → CONVERSATION + TTS ==========
                            if response_text and str(response_text).strip():
                                clean_text = str(response_text).strip()
                                window._schedule(
                                    lambda txt=clean_text: window._append_history("Friday", txt)
                                )
                                voice_manager.speak(clean_text)
                                return

                            # ========== SINON → STATUT GÉNÉRIQUE ==========
                            success = getattr(res, "success", False) if res else False
                            status_icon = "✅" if success else "❌"
                            window._schedule(
                                lambda: window._append_history(
                                    "Friday", f"{status_icon} {code}"
                                )
                            )

                            if success:
                                voice_manager.speak("Tâche accomplie avec succès.")
                            else:
                                error_msg = getattr(res, "error", f"Code: {code}") if res else f"Code: {code}"
                                window._schedule(
                                    lambda msg=error_msg: window._append_log(f"❌ Erreur: {msg}")
                                )
                                voice_manager.speak(f"Échec. {error_msg}")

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
