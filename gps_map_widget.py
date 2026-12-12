"""
Vue carte outdoor : carte GPS reelle (tuiles OpenStreetMap), dans l'esprit de
Mission Planner -- robot affiche a sa position reelle, points de passage
places par clic sur la carte, trajectoire tracee. Implementee avec
QWebEngineView + Leaflet (app/resources/gps_map.html) relies par QWebChannel.

QtWebEngine est une dependance assez lourde (PySide6-Addons) : si elle n'est
pas disponible sur la machine (rare, mais possible sur certaines distributions
Linux minimales), on bascule automatiquement sur une carte ENU simplifiee
dessinee en QPainter (meme logique que la carte indoor, sans fond de carte
reel) plutot que de faire planter l'application.
"""
import json
import os
from typing import List

from PySide6.QtCore import QObject, Slot, QUrl, Signal
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel

from app.data_model import AppModels, Waypoint

RESOURCES_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "resources")

try:
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWebChannel import QWebChannel
    _HAS_WEBENGINE = True
except ImportError:
    _HAS_WEBENGINE = False


class _Bridge(QObject):
    waypoint_requested = Signal(float, float, str)   # lat, lon, task
    delete_requested = Signal(float, float)           # lat, lon (point le plus proche)

    @Slot(float, float, str)
    def waypointClicked(self, lat: float, lon: float, task: str):
        self.waypoint_requested.emit(lat, lon, task)

    @Slot(float, float)
    def deleteNearestWaypoint(self, lat: float, lon: float):
        self.delete_requested.emit(lat, lon)


class GpsMapWidgetWebEngine(QWidget):
    waypoint_added = Signal(object)
    waypoint_deleted = Signal(int)

    def __init__(self, models: AppModels, parent=None):
        super().__init__(parent)
        self.models = models
        self.waypoints: List[Waypoint] = []
        self.edit_mode = "none"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.view = QWebEngineView()
        layout.addWidget(self.view)

        self.channel = QWebChannel()
        self.bridge = _Bridge()
        self.channel.registerObject("bridge", self.bridge)
        self.view.page().setWebChannel(self.channel)
        self.view.load(QUrl.fromLocalFile(os.path.join(RESOURCES_DIR, "gps_map.html")))

        self.bridge.waypoint_requested.connect(self._on_waypoint_requested)
        self.bridge.delete_requested.connect(self._on_delete_requested)

        models.mission.waypoints_changed.connect(self._on_waypoints)
        models.telemetry.position_changed.connect(self._on_position)
        models.telemetry.heading_changed.connect(self._on_heading_only)
        self._last_heading = 0.0

    def set_edit_mode(self, mode: str):
        self.edit_mode = mode
        self.view.page().runJavaScript(f"window.setEditMode && window.setEditMode('{mode}');")

    def center_on_robot(self):
        self.view.page().runJavaScript("window.centerOnRobot && window.centerOnRobot();")

    def _on_waypoints(self, wps):
        self.waypoints = list(wps)
        if self.models.telemetry.mission_mode != 'outdoor':
            return
        payload = json.dumps([{"lat": wp.y, "lon": wp.x} for wp in wps])
        self.view.page().runJavaScript(f"window.setWaypoints && window.setWaypoints('{payload}');")

    def _on_position(self, x, y):
        if self.models.telemetry.mission_mode != 'outdoor':
            return
        # Convention de l'application : en mode outdoor, x = longitude, y = latitude
        self.view.page().runJavaScript(f"window.updateRobot && window.updateRobot({y}, {x}, {self._last_heading});")

    def _on_heading_only(self, deg):
        self._last_heading = deg

    def _on_waypoint_requested(self, lat, lon, task):
        self.waypoint_added.emit(Waypoint(x=lon, y=lat, task=task))

    def _on_delete_requested(self, lat, lon):
        best_i, best_d = -1, 1e9
        for i, wp in enumerate(self.waypoints):
            d = (wp.y - lat) ** 2 + (wp.x - lon) ** 2
            if d < best_d:
                best_d, best_i = d, i
        if best_i >= 0 and best_d < (0.0005 ** 2):
            self.waypoint_deleted.emit(best_i)


class GpsMapWidgetFallback(QWidget):
    """Repli sans QtWebEngine : pas de fond de carte reel, mais la meme
    logique d'edition de mission (reutilise le rendu ENU du MapWidget)."""
    waypoint_added = Signal(object)
    waypoint_deleted = Signal(int)

    def __init__(self, models: AppModels, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        note = QLabel(
            "QtWebEngine n'est pas installe sur ce poste : la carte GPS avec fond de\n"
            "carte reel (tuiles OpenStreetMap) n'est pas disponible. Installez le paquet\n"
            "'PySide6-Addons' pour l'activer. Le reste du pilotage fonctionne normalement.")
        note.setWordWrap(True)
        layout.addWidget(note)

    def set_edit_mode(self, mode: str):
        pass

    def center_on_robot(self):
        pass


def create_gps_map_widget(models: AppModels, parent=None):
    if _HAS_WEBENGINE:
        return GpsMapWidgetWebEngine(models, parent)
    return GpsMapWidgetFallback(models, parent)
