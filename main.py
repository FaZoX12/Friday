"""Main application entry point for Friday V2.

Lance depuis la racine du projet (dossier parent de src/).
Charge les variables d'environnement AVANT tout import métier.
"""

import sys
from pathlib import Path
import ctypes

def run_as_admin():
    """Relance le script avec les privilèges Administrateur sous Windows."""
    if sys.platform == 'win32':
        try:
            if not ctypes.windll.shell32.IsUserAnAdmin():
                # Relance le script avec élévation UAC
                ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, " ".join(sys.argv), None, 1)
                sys.exit(0)
        except Exception as e:
            print(f"⚠️ Erreur lors de l'élévation des privilèges: {e}")

# Élévation UAC automatique (Nécessaire pour WMI/Sondes)
run_as_admin()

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
from src.ui.hud_window import HUDWindow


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

    # 2. Build the HUD Window
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    
    # === OPTIMISATION GPU: Forcer l'accélération matérielle OpenGL/DirectX ===
    os.environ["QT_QUICK_BACKEND"] = "opengl"
    
    # Forcer le backend RHI à utiliser OpenGL (accélération GPU stricte)
    os.environ["QSG_RHI_BACKEND"] = "opengl"
    
    # === CORRECTION DPI: Éviter le crash SetProcessDpiAwarenessContext ===
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
    os.environ["QT_DPI_AWARENESS"] = "system"
    
    # Activer l'accélération matérielle stricte (Desktop OpenGL) si disponible
    if hasattr(Qt, 'AA_UseDesktopOpenGL'):
        QApplication.setAttribute(Qt.AA_UseDesktopOpenGL)
    
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)

    # === CORRECTIF OPENGL CRITIQUE ===
    # Le QSurfaceFormat GLOBAL doit être défini AVANT la création de QApplication.
    # Sinon le QOpenGLWidget hérite d'un contexte incomplet (pas de depth buffer,
    # pas de stencil) ce qui provoque du z-fighting et des artefacts de clipping
    # à chaque changement de focus / repaint.
    from PySide6.QtGui import QSurfaceFormat
    fmt = QSurfaceFormat()
    fmt.setDepthBufferSize(24)
    fmt.setStencilBufferSize(8)
    fmt.setSamples(4)           # 4x MSAA antialiasing
    fmt.setSwapInterval(1)      # VSync ON (évite le tearing)
    fmt.setSwapBehavior(QSurfaceFormat.DoubleBuffer)
    QSurfaceFormat.setDefaultFormat(fmt)

    print("🚀 INFO: Accélération matérielle GPU (OpenGL) activée pour le rendu PySide6.")
    print("🎯 INFO: QSurfaceFormat global configuré (depth=24, stencil=8, MSAA=4x, VSync).")
    
    app = QApplication.instance() or QApplication(sys.argv)

    window = HUDWindow(
        conversation=conversation_manager,
        status=status_provider,
        kill_switch=confirmation_handler.emergency_stop,
        title="Friday V2 — J.A.R.V.I.S. HUD",
        voice_manager=voice_manager,
    )

    # 3. Configure the GUI Confirmation dialog callback
    def make_gui_confirmation(app_window: any) -> any:
        def confirm_action(task: any, risk: any) -> bool:
            result_holder = {"allowed": False}
            event = threading.Event()

            def ask_gui() -> None:
                task_desc = getattr(task, "description", str(task))
                # Utiliser la boite de dialogue sécurisée du HUD
                ans = app_window.show_security_prompt(
                    title=f"Alerte de Sécurité ({risk.value.upper()})",
                    message=(
                        f"Friday souhaite exécuter l'action risquée suivante :\n\n"
                        f"\"{task_desc}\"\n\n"
                        f"Niveau de risque : {risk.value.upper()}\n\n"
                        f"Autorisez-vous cette action ?"
                    )
                )
                result_holder["allowed"] = ans
                event.set()

            app_window._schedule(ask_gui)
            event.wait()
            return result_holder["allowed"]

        return confirm_action

    # 4. Set the confirm function once the application is loaded
    def inject_confirm_hook() -> None:
        if window._application is not None:
            confirmation_handler.set_confirm_fn(
                make_gui_confirmation(window)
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
    
    import concurrent.futures
    # Moteur d'exécution unique: garantit que Playwright et Friday tournent toujours sur le même thread
    worker_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="friday-worker")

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
                                        or res.output.get("vision_analysis")
                                        or res.output.get("analysis")
                                        or res.output.get("summary")
                                        or res.output.get("search_results")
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

                            # ========== GESTION FALLBACK HYBRIDE ==========
                            if hasattr(res, "output") and isinstance(res.output, dict):
                                if res.output.get("keyboard_requested"):
                                    status_provider.set_metadata("keyboard_requested", True)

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

                    if not stop_voice_event.is_set():
                        try:
                            worker_executor.submit(run_v_conv, text)
                        except Exception:
                            pass # Ignorer silencieusement si fermé ou erreur

            time.sleep(0.05)

    voice_thread = threading.Thread(
        target=voice_listener_loop,
        name="friday-voice-listener",
        daemon=True,
    )
    voice_thread.start()

    # --- Connexion du clavier virtuel holographique ---
    def handle_keyboard_input(text: str) -> None:
        window._append_log("⌨️ Input clavier capturé")
        window._append_history("Vous (Clavier)", text)
        worker_executor.submit(run_v_conv, text)

    window.text_submitted.connect(handle_keyboard_input)

    # 8. Run GUI loop
    try:
        window.run()
    finally:
        stop_voice_event.set()
        try:
            worker_executor.shutdown(wait=False, cancel_futures=True)
        except TypeError:
            # Fallback for older Python versions
            worker_executor.shutdown(wait=False)
        voice_thread.join(timeout=1.0)

        # Shutdown plugins
        for name in list(plugin_manager._plugins.keys()):
            plugin_manager.unload(name)

        print("👋 Friday V2 arrêté proprement")


if __name__ == "__main__":
    main()
