"""
Interface commune entre les deux sources de donnees possibles :
  - ros_client.RosDataSource   : connexion reelle via rosbridge (roslibpy)
  - simulator.SimulatorDataSource : simulateur embarque, aucune dependance reseau

Le reste de l'application (fenetre principale, widgets) ne manipule QUE cette
interface. Changer de source = changer une seule ligne dans main_window.py.
C'est la garantie d'ingenierie demandee : le simulateur exerce exactement les
memes commandes que le pilotage reel, pas un chemin de code separe.
"""
from abc import ABC, abstractmethod
from typing import List
from app.data_model import AppModels, Waypoint


class DataSource(ABC):
    def __init__(self, models: AppModels):
        self.models = models

    @abstractmethod
    def connect(self) -> None:
        """Etablit la connexion (ou demarre le simulateur)."""

    @abstractmethod
    def disconnect(self) -> None:
        """Coupe proprement la connexion (ou arrete le simulateur)."""

    @abstractmethod
    def set_mission_mode(self, mode: str) -> None:
        """mode = 'indoor' | 'outdoor'. Doit in fine positionner le parametre
        ROS2 mission_mode de mode_switch_node (reel) ou l'etat interne
        (simulateur)."""

    @abstractmethod
    def send_mission(self, waypoints: List[Waypoint]) -> None:
        """Envoie la liste complete des points de passage de la mission."""

    @abstractmethod
    def send_mission_control(self, command: str) -> None:
        """command = 'start' | 'pause' | 'stop'."""

    @abstractmethod
    def send_cmd_vel(self, linear: float, angular: float) -> None:
        """Teleoperation manuelle directe (/cmd_vel)."""

    @abstractmethod
    def send_ptz(self, pan: float, tilt: float, zoom: float) -> None:
        """Commande PTZ Tapo C210. pan/tilt in [-1, 1], zoom in [0, 1]."""

    @abstractmethod
    def send_dock_command(self, dock: bool) -> None:
        """dock=True pour accoster, False pour quitter l'accostage."""

    @abstractmethod
    def camera_stream_url(self, camera: str) -> str:
        """camera = 'tapo' | 'realsense' | 'kinect'. Retourne l'URL MJPEG
        (web_video_server) ou une URL interne 'sim://<camera>' en simulation."""
