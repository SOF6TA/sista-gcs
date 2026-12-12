"""Barre inferieure : accostage, eclairage, audio, et selecteur de vues
(Carte / PTZ / Avant / Arriere) -- comme la barre inferieure d'OutdoorNav."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget, QHBoxLayout, QPushButton, QComboBox


class BottomBar(QWidget):
    dock_requested = Signal(bool)          # True = accoster, False = quitter l'accostage
    lights_changed = Signal(str)           # "off" | "on" | "auto"
    audio_toggled = Signal(bool)
    view_changed = Signal(str)             # "map" | "ptz" | "front" | "back"
    export_map_requested = Signal()        # instantane PNG horodate + journalise de la vue carte

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background:#132743;color:white;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)

        self.btn_dock = QPushButton("Accoster")
        self.btn_undock = QPushButton("Quitter l'accostage")
        self.btn_dock.clicked.connect(lambda: self.dock_requested.emit(True))
        self.btn_undock.clicked.connect(lambda: self.dock_requested.emit(False))
        lay.addWidget(self.btn_dock)
        lay.addWidget(self.btn_undock)

        self.lights_box = QComboBox()
        self.lights_box.addItems(["Eclairage : eteint", "Eclairage : allume", "Eclairage : auto"])
        self.lights_box.currentIndexChanged.connect(
            lambda i: self.lights_changed.emit(["off", "on", "auto"][i]))
        lay.addWidget(self.lights_box)

        self.btn_audio = QPushButton("Audio : inactif")
        self.btn_audio.setCheckable(True)
        self.btn_audio.toggled.connect(self._on_audio_toggled)
        lay.addWidget(self.btn_audio)

        lay.addStretch(1)

        self.btn_export_map = QPushButton("Exporter la carte")
        self.btn_export_map.clicked.connect(self.export_map_requested.emit)
        lay.addWidget(self.btn_export_map)

        self.views_box = QComboBox()
        self.views_box.addItems(["Vue : Carte", "Vue : PTZ (Tapo C210)", "Vue : Avant (RealSense)", "Vue : Arriere (Kinect)"])
        self.views_box.currentIndexChanged.connect(
            lambda i: self.view_changed.emit(["map", "ptz", "front", "back"][i]))
        lay.addWidget(self.views_box)

    def _on_audio_toggled(self, checked):
        self.btn_audio.setText("Audio : actif" if checked else "Audio : inactif")
        self.audio_toggled.emit(checked)
