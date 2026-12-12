"""
Modele de donnees partage (Qt Signals) entre la source de donnees -- connexion
reelle rosbridge (ros_client.py) OU simulateur embarque (simulator.py) -- et
tous les widgets. Les widgets ne savent JAMAIS si les donnees viennent du
robot reel ou du simulateur : ils ecoutent uniquement ces signaux. C'est ce
qui garantit qu'un "vrai simulateur de toutes les fonctions" exerce
exactement le meme chemin de code que le pilotage reel.
"""
from dataclasses import dataclass, field
from typing import List, Optional
from PySide6.QtCore import QObject, Signal


@dataclass
class Waypoint:
    x: float            # metres (indoor) ou longitude (outdoor, selon mode)
    y: float             # metres (indoor) ou latitude (outdoor)
    task: str = "goto"   # goto | inspect | dock


@dataclass
class OccupancyGridData:
    width: int
    height: int
    resolution: float          # m/cellule
    origin_x: float
    origin_y: float
    data: bytes                 # valeurs -1..100, format nav_msgs/OccupancyGrid


class TelemetryModel(QObject):
    """Etat instantane du robot. Chaque champ a son signal propre pour que
    les widgets ne se redessinent que lorsque leur donnee change reellement."""

    battery_changed = Signal(float)          # pourcentage 0-100
    voltage_changed = Signal(float)          # volts
    position_changed = Signal(float, float)  # x, y (m, repere local) OU lon, lat (deg, outdoor)
    heading_changed = Signal(float)          # degres, 0 = Nord
    gps_fix_changed = Signal(str)            # "none" | "spp" | "sbas" | "rtk"
    link_quality_changed = Signal(str, int)  # nom du lien actif, 0-4 barres
    mission_mode_changed = Signal(str)       # "indoor" | "outdoor"
    connection_state_changed = Signal(str)   # "disconnected" | "connecting" | "connected"
    mavros_state_changed = Signal(str, bool) # mode ArduRover (MANUAL/GUIDED/AUTO), armed
    docked_changed = Signal(bool)

    def __init__(self):
        super().__init__()
        self.battery_pct = 100.0
        self.voltage = 12.6
        self.x = 0.0
        self.y = 0.0
        self.heading = 0.0
        self.gps_fix = "none"
        self.link_name = "Wi-Fi"
        self.link_bars = 4
        self.mission_mode = "indoor"
        self.connection_state = "disconnected"
        self.mavros_mode = "MANUAL"
        self.armed = False
        self.docked = False

    def set_battery(self, pct: float, volts: float):
        self.battery_pct, self.voltage = pct, volts
        self.battery_changed.emit(pct)
        self.voltage_changed.emit(volts)

    def set_position(self, x: float, y: float):
        self.x, self.y = x, y
        self.position_changed.emit(x, y)

    def set_heading(self, deg: float):
        self.heading = deg % 360.0
        self.heading_changed.emit(self.heading)

    def set_gps_fix(self, fix: str):
        self.gps_fix = fix
        self.gps_fix_changed.emit(fix)

    def set_link(self, name: str, bars: int):
        self.link_name, self.link_bars = name, bars
        self.link_quality_changed.emit(name, bars)

    def set_mission_mode(self, mode: str):
        self.mission_mode = mode
        self.mission_mode_changed.emit(mode)

    def set_connection_state(self, state: str):
        self.connection_state = state
        self.connection_state_changed.emit(state)

    def set_mavros_state(self, mode: str, armed: bool):
        self.mavros_mode, self.armed = mode, armed
        self.mavros_state_changed.emit(mode, armed)

    def set_docked(self, docked: bool):
        self.docked = docked
        self.docked_changed.emit(docked)


class MissionModel(QObject):
    """Points de passage + etat d'execution de la mission (Nav2
    FollowWaypoints, relaye par mission_relay_node cote robot)."""

    waypoints_changed = Signal(list)          # List[Waypoint]
    mission_state_changed = Signal(str)       # "idle" | "running" | "paused"
    progress_changed = Signal(float)          # 0-100
    current_index_changed = Signal(int)
    path_trace_point = Signal(float, float)

    def __init__(self):
        super().__init__()
        self.waypoints: List[Waypoint] = []
        self.state = "idle"
        self.progress = 0.0
        self.current_index = -1

    def set_waypoints(self, wps: List[Waypoint]):
        self.waypoints = wps
        self.waypoints_changed.emit(wps)

    def add_waypoint(self, wp: Waypoint):
        self.waypoints.append(wp)
        self.waypoints_changed.emit(self.waypoints)

    def remove_waypoint(self, index: int):
        if 0 <= index < len(self.waypoints):
            del self.waypoints[index]
            self.waypoints_changed.emit(self.waypoints)

    def set_state(self, state: str):
        self.state = state
        self.mission_state_changed.emit(state)

    def set_progress(self, pct: float):
        self.progress = pct
        self.progress_changed.emit(pct)

    def set_current_index(self, idx: int):
        self.current_index = idx
        self.current_index_changed.emit(idx)


class GroundRobotModel(QObject):
    """Etat instantane du second agent cooperant : le robot terrestre a
    entrainement differentiel (architecture air-sol ROS2 du dossier
    Canevas-label-Projet-Innovant). Ajoute SANS modifier TelemetryModel, qui
    reste l'etat du premier agent (le drone/l'UGV pilote historiquement par
    SISTA GCS) -- les deux modeles coexistent, c'est la base de toute vue de
    collaboration air-sol (fusion de carte, budget de liaison partage, etc.).
    Champs volontairement minimaux pour ce premier increment : position/cap/
    batterie/liaison, suffisant pour un affichage carte et une fusion SLAM
    (ICP) de demonstration -- PAS un noeud ROS2 reel, aucun robot terrestre
    materiel connecte a cette session."""

    position_changed = Signal(float, float)  # x, y (m, repere local partage avec l'agent air)
    heading_changed = Signal(float)          # degres, 0 = Nord
    battery_changed = Signal(float, float)   # pourcentage 0-100, volts
    link_quality_changed = Signal(str, int)  # nom du lien actif, 0-4 barres
    status_changed = Signal(str)             # texte d'etat libre ("patrouille", "a l'arret", ...)

    def __init__(self):
        super().__init__()
        self.x = 2.5
        self.y = 2.5
        self.heading = 0.0
        self.battery_pct = 100.0
        self.voltage = 12.6
        self.link_name = "Wi-Fi"
        self.link_bars = 4
        self.status = "patrouille"

    def set_position(self, x: float, y: float):
        self.x, self.y = x, y
        self.position_changed.emit(x, y)

    def set_heading(self, deg: float):
        self.heading = deg % 360.0
        self.heading_changed.emit(self.heading)

    def set_battery(self, pct: float, volts: float):
        self.battery_pct, self.voltage = pct, volts
        self.battery_changed.emit(pct, volts)

    def set_link(self, name: str, bars: int):
        self.link_name, self.link_bars = name, bars
        self.link_quality_changed.emit(name, bars)

    def set_status(self, status: str):
        self.status = status
        self.status_changed.emit(status)


class MapModel(QObject):
    """Carte d'occupation (SLAM Toolbox, /map) pour la vue indoor."""

    grid_changed = Signal(object)  # OccupancyGridData

    def __init__(self):
        super().__init__()
        self.grid: Optional[OccupancyGridData] = None

    def set_grid(self, grid: OccupancyGridData):
        self.grid = grid
        self.grid_changed.emit(grid)


class StatusLogModel(QObject):
    entry_added = Signal(str, str, str)  # horodatage, message, niveau (ok|warn|crit)

    def add(self, timestamp: str, message: str, level: str = "ok"):
        self.entry_added.emit(timestamp, message, level)


@dataclass
class AppModels:
    """Regroupe tous les modeles pour les passer en un seul objet aux
    widgets et aux deux sources de donnees (reel / simulateur)."""
    telemetry: TelemetryModel = field(default_factory=TelemetryModel)
    mission: MissionModel = field(default_factory=MissionModel)
    occupancy_map: MapModel = field(default_factory=MapModel)
    log: StatusLogModel = field(default_factory=StatusLogModel)
    ground_robot: GroundRobotModel = field(default_factory=GroundRobotModel)
