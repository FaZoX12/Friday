"""Widget de télémétrie holographique (CPU / GPU) intégré au HUD."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QFrame, QHBoxLayout

class TelemetryWidget(QWidget):
    """Affiche les statistiques CPU et GPU avec un style QSS Sci-Fi."""

    def __init__(self, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.setFixedSize(320, 160)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        
        self.show_cpu = False
        self.show_gpu = False
        
        # Styleshoot QSS "Sci-Fi / High-Tech"
        self.setStyleSheet("""
            QWidget#MainContainer {
                background-color: rgba(0, 15, 30, 180);
                border: 1px solid rgba(0, 200, 255, 120);
                border-radius: 10px;
            }
            QLabel.Title {
                color: #00ffff;
                font-family: 'Consolas', monospace;
                font-size: 14px;
                font-weight: bold;
            }
            QLabel.Value {
                color: #dce6ff;
                font-family: 'Consolas', monospace;
                font-size: 12px;
            }
            QLabel.Temp {
                color: #ff9600;
                font-family: 'Consolas', monospace;
                font-size: 13px;
                font-weight: bold;
            }
            QFrame.BarBackground {
                background-color: rgba(10, 30, 50, 180);
                border-radius: 2px;
            }
            QFrame.BarFill {
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(0,150,255,150), stop:1 rgba(0,255,255,255));
                border-radius: 2px;
            }
        """)

        # Container principal
        self.container = QFrame(self)
        self.container.setObjectName("MainContainer")
        self.container.setFixedSize(320, 160)
        
        layout = QVBoxLayout(self.container)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        # Module CPU
        self.cpu_frame = QFrame()
        cpu_layout = QVBoxLayout(self.cpu_frame)
        cpu_layout.setContentsMargins(0, 0, 0, 0)
        cpu_layout.setSpacing(2)
        
        cpu_header = QHBoxLayout()
        self.cpu_title = QLabel("CPU")
        self.cpu_title.setProperty("class", "Title")
        self.cpu_load = QLabel("LOAD: 0.0%")
        self.cpu_load.setProperty("class", "Value")
        self.cpu_temp_lbl = QLabel("TEMP: N/A")
        self.cpu_temp_lbl.setProperty("class", "Temp")
        
        cpu_header.addWidget(self.cpu_title)
        cpu_header.addStretch()
        cpu_header.addWidget(self.cpu_load)
        cpu_header.addSpacing(15)
        cpu_header.addWidget(self.cpu_temp_lbl)
        
        self.cpu_bar_bg = QFrame()
        self.cpu_bar_bg.setProperty("class", "BarBackground")
        self.cpu_bar_bg.setFixedHeight(8)
        self.cpu_bar_fill = QFrame(self.cpu_bar_bg)
        self.cpu_bar_fill.setProperty("class", "BarFill")
        self.cpu_bar_fill.setFixedHeight(8)
        self.cpu_bar_fill.setFixedWidth(0)
        
        cpu_layout.addLayout(cpu_header)
        cpu_layout.addWidget(self.cpu_bar_bg)
        layout.addWidget(self.cpu_frame)

        # Module GPU
        self.gpu_frame = QFrame()
        gpu_layout = QVBoxLayout(self.gpu_frame)
        gpu_layout.setContentsMargins(0, 0, 0, 0)
        gpu_layout.setSpacing(2)
        
        gpu_header = QHBoxLayout()
        self.gpu_title = QLabel("GPU")
        self.gpu_title.setProperty("class", "Title")
        self.gpu_load = QLabel("LOAD: 0.0%")
        self.gpu_load.setProperty("class", "Value")
        self.gpu_temp_lbl = QLabel("TEMP: N/A")
        self.gpu_temp_lbl.setProperty("class", "Temp")
        
        gpu_header.addWidget(self.gpu_title)
        gpu_header.addStretch()
        gpu_header.addWidget(self.gpu_load)
        gpu_header.addSpacing(15)
        gpu_header.addWidget(self.gpu_temp_lbl)
        
        self.gpu_bar_bg = QFrame()
        self.gpu_bar_bg.setProperty("class", "BarBackground")
        self.gpu_bar_bg.setFixedHeight(8)
        self.gpu_bar_fill = QFrame(self.gpu_bar_bg)
        self.gpu_bar_fill.setProperty("class", "BarFill")
        self.gpu_bar_fill.setFixedHeight(8)
        self.gpu_bar_fill.setFixedWidth(0)
        
        gpu_layout.addLayout(gpu_header)
        gpu_layout.addWidget(self.gpu_bar_bg)
        layout.addWidget(self.gpu_frame)
        
        layout.addStretch()
        
        # Timer de rafraîchissement 2s
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self._poll_hardware)
        
    def showEvent(self, event) -> None:
        """Positionnement dynamique à chaque apparition (Exclusion 50px + centre 800x800)."""
        super().showEvent(event)
        
        # Démarrer le timer à l'affichage
        if not self.refresh_timer.isActive():
            self.refresh_timer.start(2000)
            self._poll_hardware() # Premier appel immédiat
        
        from PySide6.QtWidgets import QApplication
        import random
        
        screen_rect = QApplication.primaryScreen().geometry()
        w_screen = screen_rect.width()
        h_screen = screen_rect.height()
        
        # Marge de sécurité 50px
        margin = 50
        
        # Zone interdite centrale 800x800
        cx = w_screen // 2
        cy = h_screen // 2
        exclusion_size = 400 # Demi-taille = rayon 400 = zone 800x800
        
        # Définition des zones autorisées (4 coins éloignés de 50px et hors de la zone 800x800)
        tw = self.width()
        th = self.height()
        
        valid_zones = [
            # Top-Left
            (margin, cx - exclusion_size - tw, margin, cy - exclusion_size - th),
            # Top-Right
            (cx + exclusion_size, w_screen - margin - tw, margin, cy - exclusion_size - th),
            # Bottom-Left
            (margin, cx - exclusion_size - tw, cy + exclusion_size, h_screen - margin - th),
            # Bottom-Right
            (cx + exclusion_size, w_screen - margin - tw, cy + exclusion_size, h_screen - margin - th)
        ]
        
        # Filtrer les zones techniquement impossibles sur les petits écrans
        possible_zones = [z for z in valid_zones if z[0] <= z[1] and z[2] <= z[3]]
        
        if possible_zones:
            chosen_zone = random.choice(possible_zones)
            random_x = random.randint(chosen_zone[0], chosen_zone[1])
            random_y = random.randint(chosen_zone[2], chosen_zone[3])
        else:
            # Fallback absolu si écran trop petit : on le met juste avec les 50px de marge
            random_x = margin
            random_y = margin
            
        self.move(random_x, random_y)

    def hideEvent(self, event):
        """Stopper le polling quand le widget est masqué."""
        super().hideEvent(event)
        self.refresh_timer.stop()

    def update_telemetry(self, data: dict) -> None:
        """Met à jour la visibilité depuis le planificateur."""
        self.show_cpu = data.get("show_cpu", False)
        self.show_gpu = data.get("show_gpu", False)
        
        self.cpu_frame.setVisible(self.show_cpu)
        self.gpu_frame.setVisible(self.show_gpu)
        
        # Force le poll initial
        if self.isVisible():
            self._poll_hardware()

    def _poll_hardware(self):
        """Lit les sondes en temps réel et met à jour l'UI."""
        if self.show_cpu:
            import psutil
            cpu_usage = psutil.cpu_percent()
            cpu_temp = 0.0
            
            try:
                import wmi
                w = wmi.WMI(namespace=r"root\wmi")
                temp_info = w.MSAcpi_ThermalZoneTemperature()
                if temp_info:
                    cpu_temp = (temp_info[0].CurrentTemperature / 10.0) - 273.15
            except Exception as e:
                self.cpu_temp_lbl.setText("TEMP: Accès Admin Requis")
            
            if cpu_temp == 0.0:
                try:
                    temps = psutil.sensors_temperatures()
                    if temps and "coretemp" in temps:
                        cpu_temp = temps["coretemp"][0].current
                except Exception:
                    pass
            
            self.cpu_load.setText(f"LOAD: {cpu_usage:.1f}%")
            if cpu_temp > 0:
                self.cpu_temp_lbl.setText(f"TEMP: {cpu_temp:.1f}°C")
            
            max_w = 290
            self.cpu_bar_fill.setFixedWidth(int((cpu_usage / 100.0) * max_w))
            self._update_color_state(self.cpu_title, self.cpu_temp_lbl, self.cpu_bar_fill, cpu_temp)
            
        if self.show_gpu:
            gpu_usage = 0.0
            gpu_temp = 0.0
            try:
                import subprocess
                output = subprocess.check_output(
                    ["nvidia-smi", "--query-gpu=temperature.gpu,utilization.gpu", "--format=csv,noheader"],
                    text=True, creationflags=subprocess.CREATE_NO_WINDOW
                )
                parts = output.strip().split(',')
                if len(parts) >= 2:
                    gpu_temp = float(parts[0].strip())
                    gpu_usage = float(parts[1].replace('%', '').strip())
            except Exception:
                self.gpu_temp_lbl.setText("TEMP: Erreur nvidia-smi")
                
            self.gpu_load.setText(f"LOAD: {gpu_usage:.1f}%")
            if gpu_temp > 0:
                self.gpu_temp_lbl.setText(f"TEMP: {gpu_temp:.1f}°C")
                
            max_w = 290
            self.gpu_bar_fill.setFixedWidth(int((gpu_usage / 100.0) * max_w))
            self._update_color_state(self.gpu_title, self.gpu_temp_lbl, self.gpu_bar_fill, gpu_temp)

    def _update_color_state(self, title_lbl: QLabel, temp_lbl: QLabel, bar: QFrame, temp: float):
        if temp > 90:
            title_lbl.setStyleSheet("color: #ff3232;")
            temp_lbl.setStyleSheet("color: #ff3232;")
            bar.setStyleSheet("background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(200,0,0,150), stop:1 rgba(255,50,50,255)); border-radius: 2px;")
        elif temp > 75:
            title_lbl.setStyleSheet("color: #ff9600;")
            temp_lbl.setStyleSheet("color: #ff9600;")
            bar.setStyleSheet("background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(200,100,0,150), stop:1 rgba(255,150,0,255)); border-radius: 2px;")
        else:
            title_lbl.setStyleSheet("color: #00ffff;")
            temp_lbl.setStyleSheet("color: #00ffff;")
            bar.setStyleSheet("background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(0,150,255,150), stop:1 rgba(0,255,255,255)); border-radius: 2px;")
