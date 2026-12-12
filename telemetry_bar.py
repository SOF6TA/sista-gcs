"""Bandeau de telemetrie : cap (boussole), position, GPS POS/DIR (RTK/SBAS/
SPP/aucun), batterie, qualite de liaison, progression de mission -- modele
repris de la barre d'etat Clearpath OutdoorNav/IndoorNav."""
import math
from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QColor, QPen
from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QProgressBar, QFrame

from app.data_model import AppModels

GPS_COLORS = {"none": "#c7433e", "spp": "#c56a1d", "sbas": "#c99a12", "rtk": "#1f8a4c"}
GPS_LABELS = {"none": "Aucun", "spp": "SPP", "sbas": "SBAS", "rtk": "RTK"}


class CompassWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(28, 28)
        self.heading = 0.0

    def set_heading(self, deg):
        self.heading = deg
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 140), 1.5))
        p.drawEllipse(2, 2, 24, 24)
        p.translate(14, 14)
        p.rotate(self.heading)
        p.setPen(QPen(QColor("#ed7d31"), 2))
        p.drawLine(0, 0, 0, -10)


class _Chip(QFrame):
    def __init__(self, label_text, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 2)
        self.label = QLabel(label_text)
        self.value = QLabel("—")
        self.value.setStyleSheet("font-weight:700;")
        lay.addWidget(self.label)
        lay.addWidget(self.value)

    def set_value(self, text, color=None):
        self.value.setText(text)
        if color:
            self.value.setStyleSheet(f"font-weight:700;color:{color};")


class TelemetryBar(QWidget):
    def __init__(self, models: AppModels, parent=None):
        super().__init__(parent)
        self.models = models
        self.setStyleSheet("background:#142942;color:white;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 10, 4)

        self.compass = CompassWidget()
        self.heading_chip = _Chip("CAP")
        self.position_chip = _Chip("POSITION")
        self.gps_pos_chip = _Chip("GPS POS")
        self.gps_dir_chip = _Chip("GPS DIR")
        self.battery_chip = _Chip("BATTERIE")
        self.link_chip = _Chip("LIAISON")

        for w in (self.compass, self.heading_chip, self.position_chip, self.gps_pos_chip,
                  self.gps_dir_chip, self.battery_chip, self.link_chip):
            lay.addWidget(w)

        lay.addWidget(QLabel("MISSION"))
        self.progress = QProgressBar()
        self.progress.setMaximum(100)
        self.progress.setTextVisible(True)
        self.progress.setFixedWidth(160)
        lay.addWidget(self.progress)
        lay.addStretch(1)

        models.telemetry.heading_changed.connect(self._on_heading)
        models.telemetry.position_changed.connect(self._on_position)
        models.telemetry.gps_fix_changed.connect(self._on_gps_fix)
        models.telemetry.battery_changed.connect(self._on_battery)
        models.telemetry.link_quality_changed.connect(self._on_link)
        models.telemetry.mission_mode_changed.connect(lambda *_: self._on_position(models.telemetry.x, models.telemetry.y))
        models.mission.progress_changed.connect(lambda v: self.progress.setValue(int(v)))

    def _on_heading(self, deg):
        self.compass.set_heading(deg)
        self.heading_chip.set_value(f"{deg:03.0f}°")

    def _on_position(self, x, y):
        if self.models.telemetry.mission_mode == 'indoor':
            self.position_chip.set_value(f"X {x:.2f} m · Y {y:.2f} m")
        else:
            self.position_chip.set_value(f"{y:.5f}°N · {x:.5f}°E")
        outdoor = self.models.telemetry.mission_mode == 'outdoor'
        self.gps_pos_chip.setEnabled(outdoor)
        self.gps_dir_chip.setEnabled(outdoor)

    def _on_gps_fix(self, fix):
        color = GPS_COLORS.get(fix, "#c7433e")
        label = GPS_LABELS.get(fix, "Aucun")
        self.gps_pos_chip.set_value(label, color)
        self.gps_dir_chip.set_value(label, color)

    def _on_battery(self, pct):
        color = "#c7433e" if pct < 20 else ("#c99a12" if pct < 40 else "#1f8a4c")
        self.battery_chip.set_value(f"{pct:.0f}%", color)

    def _on_link(self, name, bars):
        self.link_chip.set_value(f"{name} ({bars}/4)")
