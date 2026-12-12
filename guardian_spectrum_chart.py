"""Petits widgets de dessin (QPainter) pour le panneau Guardian Station :
spectre RF en barres, carte simplifiee de la flotte, historique d'attaques.
Meme technique que app/widgets/map_widget.py (dessin direct, pas de
dependance graphique supplementaire -- plus simple a empaqueter en .deb/.exe)."""
from typing import List, Optional

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QFont
from PySide6.QtWidgets import QWidget

from app.guardian.engine import N_BINS, GPS_BIN


class SpectrumChart(QWidget):
    """Barres du spectre RF synthetique (-120..-55 dBm), bande GPS L1
    marquee au centre."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(160)
        self.spectrum: List[float] = [-108.0] * N_BINS
        self.label = "normal"

    def set_spectrum(self, spectrum: List[float], label: str):
        self.spectrum = spectrum
        self.label = label
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#0A1220"))

        vmin, vmax = -120.0, -55.0
        bar_w = w / N_BINS
        color = {"normal": "#22C55E", "spoof": "#F0453D", "jam": "#FF7A1A",
                 "multi": "#F0453D"}.get(self.label, "#29A9FF")
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor(color)))
        for i, v in enumerate(self.spectrum):
            frac = (v - vmin) / (vmax - vmin)
            bar_h = max(1.0, frac * (h - 4))
            p.drawRect(QRectF(i * bar_w, h - bar_h, max(1.0, bar_w - 1), bar_h))

        # bande GPS L1 (centre)
        p.setPen(QPen(QColor("#EAF0FA55"), 1, Qt.DashLine))
        gx = GPS_BIN * bar_w
        p.drawLine(int(gx), 0, int(gx), h)


class RiskGauge(QWidget):
    """Barre segmentee de niveau de risque (10 segments, type jauge Mission
    Planner / Guardian Station)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(18)
        self.risk = 12

    def set_risk(self, risk: int):
        self.risk = risk
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n = 10
        filled = round(self.risk / 10)
        gap = 4
        seg_w = (self.width() - gap * (n - 1)) / n
        for i in range(n):
            lit = i < filled
            if not lit:
                color = QColor("#1B2740")
            elif i < 3:
                color = QColor("#22C55E")
            elif i < 6:
                color = QColor("#F0B429")
            else:
                color = QColor("#F0453D")
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(color))
            p.drawRoundedRect(QRectF(i * (seg_w + gap), 0, seg_w, self.height()), 3, 3)


class FleetMap(QWidget):
    """Carte simplifiee de la flotte (positions normalisees 0-100) --
    pastille orange = station sol, cercles = drones, rouge = cible d'alerte."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(160)
        self.drones = []
        self.alert_idx = -1
        self.station = (50, 78)

    def set_data(self, drones, alert_idx: int, station=(50, 78)):
        self.drones = drones
        self.alert_idx = alert_idx
        self.station = station
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#0A1220"))

        def to_px(x, y):
            return QRectF(x / 100 * w - 6, y / 100 * h - 6, 12, 12)

        # station sol
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor("#FF7A1A")))
        p.drawEllipse(to_px(*self.station))

        for d in self.drones:
            alert = (d.id == self.alert_idx)
            color = QColor("#F0453D") if alert else QColor("#29A9FF")
            p.setBrush(QBrush(color))
            p.drawEllipse(to_px(d.x, d.y))
            p.setPen(QPen(QColor("#EAF0FA"), 1))
            p.drawText(int(d.x / 100 * w) + 9, int(d.y / 100 * h) + 4, f"DR-{d.id + 1:02d}")
            p.setPen(Qt.NoPen)


class HistoryBars(QWidget):
    """Barres horizontales -- historique des attaques (type, compte)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(110)
        self.counts = {}
        self.labels = {"spoof": "GPS Spoofing", "jam": "RF Jamming",
                       "injection": "Injection", "ddos": "DDoS"}
        self.colors = {"spoof": "#F0453D", "jam": "#FF7A1A",
                       "injection": "#F0B429", "ddos": "#2979FF"}

    def set_counts(self, counts: dict):
        self.counts = counts
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        items = list(self.counts.items())
        if not items:
            return
        row_h = self.height() / len(items)
        max_v = max(1, max(v for _, v in items))
        for i, (key, count) in enumerate(items):
            y = i * row_h
            p.setPen(QColor("#8291AC"))
            p.drawText(4, int(y + row_h * 0.65), self.labels.get(key, key))
            bar_x0 = 130
            bar_w = (w - bar_x0 - 40) * (count / max_v)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(self.colors.get(key, "#29A9FF"))))
            p.drawRect(QRectF(bar_x0, y + row_h * 0.25, max(2.0, bar_w), row_h * 0.5))
            p.setPen(QColor("#EAF0FA"))
            p.drawText(int(bar_x0 + bar_w) + 6, int(y + row_h * 0.65), str(count))
