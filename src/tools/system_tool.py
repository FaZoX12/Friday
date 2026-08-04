"""System Tool - Contrôle du système Windows.

CORRECTION v3.0 — Nouvelles capacités:
- `analyze_screen`: Prend un screenshot et l'envoie au modèle de vision
  (Gemini Flash Lite) avec un prompt contextuel. Permet à Friday de
  "voir" ce qui se passe à l'écran (notifications, messages, etc.)
  sans OCR local (Tesseract inutile).
- `kill_process`: Force la fermeture d'une application via taskkill.
"""

import logging
import os
import subprocess
import tempfile
from typing import Any, Dict, Optional

from ..agent.interfaces import ExecutionResult, RiskLevel
from .base_tool import BaseTool

logger = logging.getLogger(__name__)


class SystemTool(BaseTool):
    """Outil de contrôle système.

    Actions: launch_program, list_windows, screenshot, kill_process,
             analyze_screen.
    Niveau de risque: MEDIUM.
    """

    name = "system"
    description = (
        "Contrôle système: lancer programmes, fermer processus (kill_process), "
        "lancer des scripts (run_script), fenêtres, capture d'écran, "
        "analyser l'écran avec la vision IA (analyze_screen), "
        "éteindre l'assistant (shutdown_agent)"
    )
    risk_level = RiskLevel.MEDIUM

    def __init__(self, llm_provider: Optional[Any] = None, status_provider: Optional[Any] = None) -> None:
        super().__init__()
        self._llm = llm_provider
        self._status = status_provider

    def _execute_impl(self, params: Dict[str, Any]) -> ExecutionResult:
        action = params.get("action", "launch_program")

        if action == "launch_program":
            return self._launch_program(params)
        elif action == "list_windows":
            return self._list_windows(params)
        elif action == "screenshot":
            return self._screenshot(params)
        elif action == "volume":
            return self._volume(params)
        elif action == "kill_process":
            return self._kill_process(params)
        elif action == "analyze_screen":
            return self._analyze_screen(params)
        elif action == "shutdown_agent":
            return self._shutdown_agent(params)
        elif action == "run_script":
            return self._run_script(params)
        elif action == "show_keyboard":
            return self._show_keyboard(params)
        elif action == "hide_keyboard":
            return self._hide_keyboard(params)
        else:
            return ExecutionResult.failure_result(
                "UNKNOWN_ACTION", "", f"Action système inconnue: {action}"
            )

    def _launch_program(self, params: Dict[str, Any]) -> ExecutionResult:
        name = params.get("name", params.get("program", params.get("app", "")))
        name_lower = name.lower()

        if not os.path.exists(name) and not self._check_app_exists(name):
            return ExecutionResult.failure_result(
                "APP_NOT_FOUND", "", f"L'application '{name}' n'est pas trouvée sur le système (non installée)."
            )

        try:
            if os.path.exists(name):
                # === CORRECTIF ELECTRON / CHROMIUM ===
                # Injecter les flags anti-occlusion pour empêcher l'écran noir
                # lors du changement de z-order via DWM.
                flags = [
                    "--disable-features=CalculateNativeWinOcclusion",
                    "--disable-backgrounding-occluded-windows",
                    "--disable-renderer-backgrounding"
                ]
                
                if name.lower().endswith(".exe"):
                    import subprocess
                    subprocess.Popen([name] + flags)
                    logger.info(f"Programme lancé via subprocess avec flags Chromium: {name}")
                else:
                    os.startfile(name)
                    logger.info(f"Programme lancé via os.startfile: {name}")
                
                self._wait_for_app_ready(os.path.basename(name))
                self._embed_app_in_hud(name, params)
                return ExecutionResult.success_result("PROGRAM_LAUNCHED", "", {"name": name, "method": "absolute_path"})
        except Exception as e:
            logger.debug(f"Erreur lancement path absolu: {e}")
            pass

        try:
            # 1. Tentative avec protocole URI (ex: discord:)
            # Très robuste pour les applications modernes Windows
            name_uri = name_lower[:-4] if name_lower.endswith(".exe") else name_lower
            if self._has_uri_protocol(name_uri):
                os.startfile(f"{name_uri}:")
                logger.info(f"Programme lancé via URI: {name_uri}:")
                self._wait_for_app_ready(name)
                self._embed_app_in_hud(name, params)
                return ExecutionResult.success_result("PROGRAM_LAUNCHED", "", {"name": name, "method": "URI"})
        except Exception:
            pass

        try:
            # 2. Tentative classique via startfile normal ou shell
            os.startfile(name)
            logger.info(f"Programme lancé via os.startfile: {name}")
            self._wait_for_app_ready(name)
            self._embed_app_in_hud(name, params)
            return ExecutionResult.success_result("PROGRAM_LAUNCHED", "", {"name": name, "method": "startfile"})
        except Exception:
            try:
                # 3. Fallback infaillible: Touche Windows + taper nom + Entrée
                import pyautogui
                import time
                logger.info(f"Fallback clavier activé pour lancer: {name}")
                pyautogui.press('win')
                time.sleep(0.5)  # Attendre l'ouverture du menu démarrer
                pyautogui.write(name, interval=0.05)
                time.sleep(0.5)  # Attendre la recherche
                pyautogui.press('enter')
                self._wait_for_app_ready(name)
                self._embed_app_in_hud(name, params)
                return ExecutionResult.success_result("PROGRAM_LAUNCHED", "", {"name": name, "method": "keyboard_fallback"})
            except Exception as e:
                return ExecutionResult.failure_result("LAUNCH_ERROR", "", f"Toutes les méthodes de lancement ont échoué pour '{name}'. Erreur: {e}")

    def _run_script(self, params: Dict[str, Any]) -> ExecutionResult:
        """Lance un script (bat, ps1, py, etc.) en arrière-plan."""
        script_path = params.get("path", "")
        args = params.get("args", [])
        
        if not os.path.exists(script_path):
            return ExecutionResult.failure_result(
                "SCRIPT_NOT_FOUND", "", f"Le script '{script_path}' est introuvable."
            )
            
        try:
            cmd = []
            if script_path.endswith('.ps1'):
                cmd = ["powershell", "-ExecutionPolicy", "Bypass", "-File", script_path] + args
            elif script_path.endswith('.py'):
                cmd = ["python", script_path] + args
            else:
                cmd = [script_path] + args
                
            logger.info(f"Lancement du script: {' '.join(cmd)}")
            
            # En arrière-plan (non-bloquant)
            subprocess.Popen(cmd, creationflags=subprocess.CREATE_NEW_CONSOLE)
            
            return ExecutionResult.success_result(
                "SCRIPT_LAUNCHED", "", {"script": script_path, "status": "running_in_background"}
            )
        except Exception as e:
            return ExecutionResult.failure_result("SCRIPT_ERROR", "", str(e))

    def _show_keyboard(self, params: Dict[str, Any]) -> ExecutionResult:
        """Affiche le clavier virtuel holographique."""
        if self._status:
            self._status.set_metadata("keyboard_requested", True)
            return ExecutionResult.success_result("KEYBOARD_SHOWN", "", "Clavier virtuel affiché avec succès.")
        return ExecutionResult.failure_result("NO_STATUS_PROVIDER", "", "Impossible d'afficher le clavier : StatusProvider manquant.")

    def _hide_keyboard(self, params: Dict[str, Any]) -> ExecutionResult:
        """Masque le clavier virtuel holographique."""
        if self._status:
            self._status.set_metadata("keyboard_requested", False)
            return ExecutionResult.success_result("KEYBOARD_HIDDEN", "", "Clavier virtuel masqué avec succès.")
        return ExecutionResult.failure_result("NO_STATUS_PROVIDER", "", "Impossible de masquer le clavier : StatusProvider manquant.")

    def _has_uri_protocol(self, protocol: str) -> bool:
        """Vérifie si le protocole URI existe dans le Registre pour éviter d'ouvrir le Store."""
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, protocol) as key:
                winreg.QueryValueEx(key, "URL Protocol")
                return True
        except Exception:
            return False

    def _check_app_exists(self, name: str) -> bool:
        """Vérifie si l'application existe via Registre (URI) ou PATH."""
        name_lower = name.lower().replace(".exe", "")
        # 1. Check PATH
        import shutil
        if shutil.which(name) or shutil.which(name_lower) or shutil.which(f"{name_lower}.exe"):
            return True
        
        # 2. Check URI in Registry
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, name_lower) as key:
                winreg.QueryValueEx(key, "URL Protocol")
                return True
        except Exception:
            pass
            
        # 3. Check App Paths in Registry
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{name_lower}.exe") as key:
                return True
        except Exception:
            pass
            
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{name_lower}.exe") as key:
                return True
        except Exception:
            pass

        return False

    def _minimize_hud(self) -> None:
        """Minimise la fenêtre principale de Friday V2 après un lancement réussi (Obsolète, remplacé par Sandbox)."""
        pass

    def _embed_app_in_hud(self, app_name: str, params: Dict[str, Any]) -> None:
        """Trouve le HWND de l'application et l'envoie au HUD pour encapsulation."""
        hwnd = self._find_main_hwnd(app_name)
        if hwnd:
            try:
                from PySide6.QtWidgets import QApplication
                from PySide6.QtCore import QMetaObject, Qt, Q_ARG
                app = QApplication.instance()
                if app:
                    for widget in app.topLevelWidgets():
                        if widget.windowTitle().startswith("Friday V2"):
                            logger.info(f"Envoi du HWND {hwnd} au HUD pour intégration Sandbox.")
                            QMetaObject.invokeMethod(widget, "embed_external_app", Qt.QueuedConnection, Q_ARG(int, hwnd))
                            params["_embedded_hwnd"] = hwnd
                            break
            except Exception as e:
                logger.error(f"Erreur lors de l'appel à embed_external_app: {e}")
        else:
            logger.warning(f"Impossible de trouver le HWND pour {app_name}. L'application ne sera pas encapsulée.")

    def _find_main_hwnd(self, app_name: str, timeout: float = 15.0) -> Optional[int]:
        """Cherche le Handle (HWND) principal de l'application lancée via ctypes avec attente active."""
        import ctypes
        from ctypes import wintypes
        import psutil
        import time

        EnumWindows = ctypes.windll.user32.EnumWindows
        EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        GetWindowTextLength = ctypes.windll.user32.GetWindowTextLengthW
        IsWindowVisible = ctypes.windll.user32.IsWindowVisible
        GetWindowThreadProcessId = ctypes.windll.user32.GetWindowThreadProcessId

        app_name_lower = app_name.lower().replace(".exe", "")
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            hwnds = []
            def callback(hwnd, lParam):
                if IsWindowVisible(hwnd):
                    length = GetWindowTextLength(hwnd)
                    if length > 0:
                        pid = wintypes.DWORD()
                        GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                        try:
                            p = psutil.Process(pid.value)
                            # Pour Electron (Discord, Brave), le nom du processus correspond souvent
                            # Ignorer Update.exe
                            if app_name_lower in p.name().lower() and "update.exe" not in p.name().lower():
                                hwnds.append(hwnd)
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            pass
                return True

            EnumWindows(EnumWindowsProc(callback), 0)
            
            if hwnds:
                # Retourne la plus grande fenêtre (probablement la principale)
                def get_window_area(hwnd):
                    rect = wintypes.RECT()
                    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
                    return (rect.right - rect.left) * (rect.bottom - rect.top)
                
                hwnds.sort(key=get_window_area, reverse=True)
                return hwnds[0]
                
            time.sleep(1.0)
            
        return None

    def _wait_for_app_ready(self, app_name: str) -> None:
        """Attente intelligente de fin de chargement (Smart Readiness)."""
        try:
            import psutil
            import time
            
            # Temps de base pour que le process apparaisse
            time.sleep(1.5)
            
            name_lower = app_name.lower().replace(".exe", "")
            procs = []
            for p in psutil.process_iter(['name']):
                try:
                    if name_lower in p.info['name'].lower():
                        procs.append(p)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            
            if not procs:
                logger.warning(f"Smart Readiness: Processus {app_name} introuvable, attente par défaut (4s).")
                time.sleep(4.0)
                return
                
            logger.info(f"Smart Readiness: Monitoring CPU de {len(procs)} processus {app_name}...")
            start_time = time.time()
            max_wait = 12.0
            
            # Mesure CPU initiale
            for p in procs:
                try:
                    p.cpu_percent(interval=None)
                except:
                    pass
                    
            time.sleep(0.5)
            
            while time.time() - start_time < max_wait:
                total_cpu = 0.0
                active_procs = 0
                for p in procs:
                    try:
                        total_cpu += p.cpu_percent(interval=None)
                        active_procs += 1
                    except:
                        pass
                
                if active_procs == 0:
                    break
                    
                # Si le CPU cumulé est faible (< 3%), l'application est probablement chargée (idle)
                if total_cpu < 3.0:
                    logger.info(f"Smart Readiness: {app_name} est idle (CPU: {total_cpu:.1f}%). Chargement terminé.")
                    # Buffer final pour le rendu UI. Beaucoup plus long pour les apps Electron lourdes (splash screen)
                    if any(heavy in app_name.lower() for heavy in ["discord", "whatsapp", "teams", "slack"]):
                        logger.info(f"Smart Readiness: Application Electron lourde détectée ({app_name}), attente prolongée du splash screen (6s)...")
                        time.sleep(6.0)
                    else:
                        time.sleep(2.5)
                    return
                
                time.sleep(0.5)
                
            logger.warning(f"Smart Readiness: Timeout atteint pour {app_name}, on continue.")
            
        except ImportError:
            import time
            logger.warning("Smart Readiness: psutil non installé. Utilisation de sleep() standard.")
            time.sleep(5.0)
        except Exception as e:
            import time
            logger.warning(f"Smart Readiness: Erreur ({e}), attente par défaut.")
            time.sleep(5.0)

    def _list_windows(self, params: Dict[str, Any]) -> ExecutionResult:
        try:
            import pyautogui
            windows = pyautogui.getAllWindows()

            window_list = [
                {
                    "title": w.title,
                    "left": w.left,
                    "top": w.top,
                    "width": w.width,
                    "height": w.height,
                    "isActive": w.isActive,
                }
                for w in windows if w.title
            ]

            return ExecutionResult.success_result(
                "WINDOWS_LISTED", "", {"windows": window_list, "count": len(window_list)}
            )
        except Exception as e:
            return ExecutionResult.failure_result("LIST_ERROR", "", str(e))

    def _screenshot(self, params: Dict[str, Any]) -> ExecutionResult:
        try:
            import pyautogui
            path = params.get("path", "screenshot.png")
            screenshot = pyautogui.screenshot(path)

            return ExecutionResult.success_result(
                "SCREENSHOT_TAKEN", "", {"path": path, "size": screenshot.size}
            )
        except Exception as e:
            return ExecutionResult.failure_result("SCREENSHOT_ERROR", "", str(e))

    def _volume(self, params: Dict[str, Any]) -> ExecutionResult:
        level = params.get("level", 50)

        try:
            import pythoncom
            pythoncom.CoInitialize()
            from ctypes import cast, POINTER
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

            devices = AudioUtilities.GetSpeakers()
            if devices is None:
                raise Exception("Aucun périphérique audio détecté par pycaw.")
                
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = cast(interface, POINTER(IAudioEndpointVolume))
            volume.SetMasterVolumeLevelScalar(level / 100, None)

            return ExecutionResult.success_result("VOLUME_SET", "", {"level": level})
        except Exception as e:
            logger.warning(f"Erreur pycaw/COM ({e}), tentative de fallback PowerShell...")
            try:
                import subprocess
                # Méthode best-effort en PowerShell (simule les touches media)
                # Ce script n'est pas parfait pour un niveau exact, mais évite de planter
                script = "$obj = new-object -com wscript.shell; for($i=0; $i -lt 50; $i++) { $obj.SendKeys([char]174) };"
                subprocess.run(["powershell", "-c", script], capture_output=True)
                return ExecutionResult.success_result("VOLUME_SET_FALLBACK", "", f"Fallback utilisé suite à l'erreur: {e}")
            except Exception as e2:
                return ExecutionResult.failure_result("VOLUME_ERROR", "", f"Échec complet: {e} | Fallback: {e2}")

    def _kill_process(self, params: Dict[str, Any]) -> ExecutionResult:
        """Force la fermeture d'un programme Windows via taskkill."""
        name = params.get("name", params.get("program", params.get("app", "")))
        if not name:
            return ExecutionResult.failure_result("MISSING_NAME", "", "Le nom du processus est requis (ex: chrome)")
            
        # S'assurer que le nom finit par .exe pour taskkill
        if not name.lower().endswith(".exe"):
            name = f"{name}.exe"
            
        try:
            logger.info(f"Tentative de fermeture forcée du processus: {name}")
            # /F : Force, /IM : Image Name (nom du processus), /T : Termine les processus enfants
            result = subprocess.run(["taskkill", "/F", "/IM", name, "/T"], capture_output=True, text=True)
            
            if result.returncode == 0:
                logger.info(f"Processus {name} fermé avec succès.")
                self._release_app_from_hud()
                return ExecutionResult.success_result("PROCESS_KILLED", "", {"name": name, "output": result.stdout.strip()})
            elif "pas introuvable" in result.stderr or "not found" in result.stderr:
                # Processus non trouvé (déjà fermé ou mauvais nom)
                logger.info(f"Le processus {name} n'a pas été trouvé (déjà fermé ?).")
                self._release_app_from_hud()
                return ExecutionResult.success_result("PROCESS_NOT_FOUND", "", f"Le processus {name} n'est pas en cours d'exécution.")
            else:
                return ExecutionResult.failure_result("KILL_FAILED", "", f"Code: {result.returncode}, Erreur: {result.stderr.strip()}")
                
        except Exception as e:
            return ExecutionResult.failure_result("KILL_ERROR", "", str(e))

    def _release_app_from_hud(self) -> None:
        """Demande au HUD de libérer l'application encapsulée et de recentrer le cercle."""
        try:
            from PySide6.QtWidgets import QApplication
            from PySide6.QtCore import QMetaObject, Qt
            app = QApplication.instance()
            if app:
                for widget in app.topLevelWidgets():
                    if widget.windowTitle().startswith("Friday V2"):
                        logger.info("Demande de libération de l'application dans la Sandbox.")
                        QMetaObject.invokeMethod(widget, "release_external_app", Qt.QueuedConnection)
                        break
        except Exception as e:
            logger.error(f"Erreur lors de l'appel à release_external_app: {e}")

    def _analyze_screen(self, params: Dict[str, Any]) -> ExecutionResult:
        """Capture un screenshot et l'envoie au modèle de vision IA.

        Permet à Friday de "voir" ce qui est affiché à l'écran :
        notifications, messages non lus, état d'une application, etc.

        Params:
            question (str): La question à poser au modèle de vision
                            (ex: "Y a-t-il des messages non lus ?")
        """
        question = params.get("question", params.get("prompt", "Décris ce que tu vois à l'écran."))

        if self._llm is None:
            return ExecutionResult.failure_result(
                "NO_LLM", "",
                "Aucun modèle de vision disponible. Le SystemTool n'a pas reçu de LLM provider."
            )

        # 1. Capture d'écran dans un fichier temporaire
        try:
            import pyautogui
            tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
            tmp_path = tmp.name
            tmp.close()
            
            pyautogui.screenshot(tmp_path)
            logger.info(f"Screenshot capturé pour analyse vision: {tmp_path}")
        except Exception as e:
            return ExecutionResult.failure_result("SCREENSHOT_ERROR", "", f"Impossible de capturer l'écran: {e}")

        # 2. Envoi au modèle de vision (Gemini Flash Lite)
        try:
            vision_prompt = (
                f"Tu es l'assistant visuel de Friday, un agent IA. "
                f"Analyse cette capture d'écran et réponds précisément à cette question:\n\n"
                f"{question}\n\n"
                f"Sois concis et factuel. Si tu vois des notifications, des pastilles "
                f"de messages non lus, ou des indicateurs visuels pertinents, décris-les "
                f"précisément. Si tu ne vois rien de pertinent, dis-le clairement."
            )

            analysis = self._llm.generate_with_image(vision_prompt, tmp_path)
            logger.info(f"Analyse vision terminée ({len(analysis)} chars)")

            return ExecutionResult.success_result(
                "SCREEN_ANALYZED", "",
                {"analysis": analysis, "question": question, "screenshot_path": tmp_path}
            )
        except Exception as e:
            return ExecutionResult.failure_result("VISION_ERROR", "", f"Erreur d'analyse vision: {e}")
        finally:
            # Nettoyage du fichier temporaire
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    def _shutdown_agent(self, params: Dict[str, Any]) -> ExecutionResult:
        """Arrête proprement l'assistant Friday."""
        logger.info("Fermeture de l'assistant demandée par l'intention utilisateur.")
        try:
            from PySide6.QtWidgets import QApplication
            from PySide6.QtCore import QMetaObject, Qt
            app = QApplication.instance()
            if app:
                for widget in app.topLevelWidgets():
                    if widget.windowTitle().startswith("Friday V2"):
                        # Appelle la méthode stop() sur le Main Thread
                        QMetaObject.invokeMethod(widget, "stop", Qt.QueuedConnection)
                        break
            else:
                import os
                os._exit(0)
            return ExecutionResult.success_result("SHUTDOWN_TRIGGERED", "", "Extinction de Friday en cours...")
        except Exception as e:
            return ExecutionResult.failure_result("SHUTDOWN_ERROR", "", f"Erreur lors de la fermeture: {e}")

    def validate_params(self, params: Dict[str, Any]) -> bool:
        action = params.get("action", "launch_program")
        valid_actions = [
            "launch_program", "list_windows", "screenshot",
            "volume", "kill_process", "analyze_screen", "shutdown_agent", "run_script",
            "show_keyboard", "hide_keyboard"
        ]
        
        if action not in valid_actions:
            return False
            
        if action in ("launch_program", "kill_process"):
            name = params.get("name", params.get("program", params.get("app", "")))
            if not name:
                return False
                
        if action == "run_script":
            if not params.get("path"):
                return False
                
        return True
