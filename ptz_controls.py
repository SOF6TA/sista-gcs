"""Curseurs de commande PTZ (Tapo C210) : pan / tilt / zoom, publies en
temps reel vers la source de donnees active (reelle ou simulateur)."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QLabel, QSlider, QPushButton


class PtzControls(QWidget):
    ptz_changed = Signal(float, float, float)   # pan, tilt, zoom in [-1,1] / [-1,1] / [0,1]
    save_position_requested = Signal()
    snapshot_requested = Signal()
    recording_toggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._recording = False
        outer = QVBoxLayout(self)

        sliders_row = QHBoxLayout()
        self.pan_slider = self._make_slider("Panoramique", -100, 100, 0)
        self.tilt_slider = self._make_slider("Inclinaison", -100, 100, 0)
        self.zoom_slider = self._make_slider("Zoom", 0, 100, 20)
        for col in (self.pan_slider, self.tilt_slider, self.zoom_slider):
            sliders_row.addLayout(col[0])
        outer.addLayout(sliders_row)

        self.pan_slider[1].valueChanged.connect(self._emit_ptz)
        self.tilt_slider[1].valueChanged.connect(self._emit_ptz)
        self.zoom_slider[1].valueChanged.connect(self._emit_ptz)

        actions_row = QHBoxLayout()
        self.btn_save = QPushButton("Enregistrer la position")
        self.btn_snapshot = QPushButton("Capturer une image")
        self.btn_record = QPushButton("Demarrer l'enregistrement")
        self.btn_save.clicked.connect(self.save_position_requested.emit)
        self.btn_snapshot.clicked.connect(self.snapshot_requested.emit)
        self.btn_record.clicked.connect(self._toggle_recording)
        for b in (self.btn_save, self.btn_snapshot, self.btn_record):
            actions_row.addWidget(b)
        outer.addLayout(actions_row)

    def _make_slider(self, name, lo, hi, default):
        col = QVBoxLayout()
        label = QLabel(name)
        slider = QSlider(Qt.Horizontal)
        slider.setRange(lo, hi)
        slider.setValue(default)
        col.addWidget(label)
        col.addWidget(slider)
        return col, slider

    def _emit_ptz(self, *_):
        pan = self.pan_slider[1].value() / 100.0
        tilt = self.tilt_slider[1].value() / 100.0
        zoom = self.zoom_slider[1].value() / 100.0
        self.ptz_changed.emit(pan, tilt, zoom)

    def _toggle_recording(self):
        self._recording = not self._recording
        self.btn_record.setText("Arreter l'enregistrement" if self._recording else "Demarrer l'enregistrement")
        self.recording_toggled.emit(self._recording)

    def center(self):
        self.pan_slider[1].setValue(0)
        self.tilt_slider[1].setValue(0)
