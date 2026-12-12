"""
Simulateur embarque -- "vrai simulateur de toutes les fonctions" demande par
l'utilisateur : il n'affiche pas des valeurs figees, il fait TOURNER la meme
logique de mission (deplacement point a point, consommation batterie, perte
de signal simulee, cap recalcule) que celle que le robot reel executerait,
en implementant EXACTEMENT la meme interface DataSource que ros_client.py.
Aucune dependance reseau : fonctionne hors connexion, sur Windows et Ubuntu.

Carte simulee : une grille d'occupation 2D generee ici (quatre "pieces"),
au meme format qu'un /map reel (nav_msgs/OccupancyGrid), pour que le widget
carte dessine exactement le meme rendu qu'avec le robot reel.
"""
import math
from datetime import datetime
from typing import List

from PySide6.QtCore import QObject, QTimer

from app.data_model import AppModels, Waypoint, OccupancyGridData
from app.data_source import DataSource

TICK_MS = 200
CRTI_LAT, CRTI_LON = 36.7538, 3.0588  # Algiers, CRTI/URFA -- position de reference, demo


def _now() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _build_demo_grid() -> OccupancyGridData:
    """Construit une grille d'occupation 10 m x 8 m (0.05 m/cellule) avec
    quatre pieces rectangulaires vides et des murs, au format OccupancyGrid :
    0 = libre, 100 = occupe, -1 (encode 0 avant +1) = inconnu."""
    res = 0.05
    w, h = 200, 160  # 10 m x 8 m
    data = bytearray([0] * (w * h))  # 0 => libre (occupancy 0, encode (+1)=1 ci-dessous)

    def set_cell(cx, cy, val):
        if 0 <= cx < w and 0 <= cy < h:
            data[cy * w + cx] = val

    def rect_walls(x0, y0, rw, rh):
        for cx in range(x0, x0 + rw):
            set_cell(cx, y0, 101)       # mur (occupancy 100 -> encode 101)
            set_cell(cx, y0 + rh, 101)
        for cy in range(y0, y0 + rh):
            set_cell(x0, cy, 101)
            set_cell(x0 + rw, cy, 101)

    rect_walls(10, 10, 70, 50)
    rect_walls(90, 10, 90, 35)
    rect_walls(10, 70, 55, 60)
    rect_walls(75, 55, 110, 75)

    return OccupancyGridData(width=w, height=h, resolution=res, origin_x=0.0, origin_y=0.0, data=bytes(data))


class SimulatorDataSource(DataSource):
    def __init__(self, models: AppModels):
        super().__init__(models)
        self.timer = QTimer()
        self.timer.setInterval(TICK_MS)
        self.timer.timeout.connect(self._tick)
        self._t = 0.0
        self._battery = 92.0
        self._x, self._y = 1.0, 1.0   # metres, repere indoor
        self._heading = 0.0
        self._mode = "indoor"
        self._docked = False
        self._link_toggle_counter = 0

        # Second agent cooperant (architecture air-sol) : robot terrestre
        # simule par une patrouille sur un carre 4 x 4 m, independamment du
        # premier agent -- PAS une vraie boucle ROS2/Nav2, juste de quoi
        # alimenter une vue de collaboration air-sol honnete (positions
        # reellement distinctes et mouvantes, pas figees).
        self._ground_patrol = [(2.5, 2.5), (6.5, 2.5), (6.5, 6.0), (2.5, 6.0)]
        self._ground_wp_idx = 0
        self._ground_x, self._ground_y = self._ground_patrol[0]
        self._ground_heading = 0.0
        self._ground_battery = 88.0

    # ------------------------------------------------------------------ #
    def connect(self) -> None:
        self.models.telemetry.set_connection_state("connecting")
        self.models.occupancy_map.set_grid(_build_demo_grid())
        self.timer.start()
        self.models.telemetry.set_connection_state("connected")
        self.models.log.add(_now(), "Simulateur demarre (aucune connexion reseau requise)", "ok")

    def disconnect(self) -> None:
        self.timer.stop()
        self.models.telemetry.set_connection_state("disconnected")
        self.models.log.add(_now(), "Simulateur arrete", "warn")

    # ------------------------------------------------------------------ #
    def set_mission_mode(self, mode: str) -> None:
        self._mode = mode
        self.models.telemetry.set_mission_mode(mode)
        self.models.log.add(_now(), f"[simulateur] mission_mode -> {mode}", "ok")

    def send_mission(self, waypoints: List[Waypoint]) -> None:
        self.models.mission.set_waypoints(waypoints)
        self.models.log.add(_now(), f"[simulateur] {len(waypoints)} point(s) de passage charges", "ok")

    def send_mission_control(self, command: str) -> None:
        if command == 'start':
            if not self.models.mission.waypoints:
                self.models.log.add(_now(), "Impossible de demarrer : aucun point de passage", "warn")
                return
            self.models.mission.set_progress(0.0)
            self.models.mission.set_current_index(0)
            self.models.mission.set_state('running')
            self.models.log.add(_now(), "[simulateur] mission demarree", "ok")
        elif command == 'pause':
            self.models.mission.set_state('paused')
            self.models.log.add(_now(), "[simulateur] mission en pause", "warn")
        elif command == 'stop':
            self.models.mission.set_state('idle')
            self.models.mission.set_progress(0.0)
            self.models.log.add(_now(), "[simulateur] mission arretee", "warn")
        elif command == 'dock':
            self._docked = True
            self.models.telemetry.set_docked(True)
            self.models.log.add(_now(), "[simulateur] accostage termine", "ok")
        elif command == 'undock':
            self._docked = False
            self.models.telemetry.set_docked(False)
            self.models.log.add(_now(), "[simulateur] robot sorti de l'accostage", "ok")

    def send_cmd_vel(self, linear: float, angular: float) -> None:
        # teleoperation manuelle directe : applique un pas de deplacement
        dt = TICK_MS / 1000.0
        self._heading = (self._heading + math.degrees(angular) * dt) % 360.0
        rad = math.radians(90.0 - self._heading)
        self._x += linear * math.cos(rad) * dt
        self._y += linear * math.sin(rad) * dt

    def send_ptz(self, pan: float, tilt: float, zoom: float) -> None:
        pass  # le simulateur ne fait pas tourner de vraie camera ; accuse reception uniquement

    def send_dock_command(self, dock: bool) -> None:
        self.send_mission_control('dock' if dock else 'undock')

    def camera_stream_url(self, camera: str) -> str:
        return f"sim://{camera}"

    # ------------------------------------------------------------------ #
    def _tick(self):
        self._t += TICK_MS / 1000.0
        dt = TICK_MS / 1000.0

        # batterie : decharge lineaire lente, realiste sur une mission de
        # ~2h (3S LiPo 2200-5200 mAh selon la chaine, cf. notes AutoElec)
        self._battery = max(0.0, self._battery - 0.003)
        volts = 9.6 + (self._battery / 100.0) * 3.0  # 3S : ~9.6V vide, ~12.6V plein
        self.models.telemetry.set_battery(self._battery, volts)

        # mission : avance vers le point de passage courant
        mission = self.models.mission
        if mission.state == 'running' and mission.waypoints:
            idx = max(0, min(mission.current_index, len(mission.waypoints) - 1))
            target = mission.waypoints[idx]
            dx, dy = target.x - self._x, target.y - self._y
            dist = math.hypot(dx, dy)
            if dist < 0.08:
                if idx + 1 < len(mission.waypoints):
                    mission.set_current_index(idx + 1)
                else:
                    mission.set_state('idle')
                    mission.set_progress(100.0)
                    self.models.log.add(_now(), "[simulateur] mission terminee", "ok")
            else:
                speed = 0.35  # m/s, coherent avec MAX_LIN_MS du noeud l298n_driver_node
                self._heading = (math.degrees(math.atan2(dx, dy)) ) % 360.0
                step = min(speed * dt, dist)
                self._x += dx / dist * step
                self._y += dy / dist * step
                pct = (idx + (1 - dist / max(0.01, math.hypot(target.x, target.y)))) / len(mission.waypoints) * 100.0
                mission.set_progress(max(0.0, min(99.0, pct)))

        self.models.telemetry.set_position(self._x, self._y)
        self.models.telemetry.set_heading(self._heading)

        # GPS simule (outdoor uniquement) : derive autour du point de reference CRTI
        if self._mode == 'outdoor':
            lat = CRTI_LAT + self._y * 0.000009
            lon = CRTI_LON + self._x * 0.000009
            self.models.telemetry.set_position(lon, lat)
            self.models.telemetry.set_gps_fix('rtk' if (int(self._t) % 20) < 17 else 'sbas')
        else:
            self.models.telemetry.set_gps_fix('none')

        # liaison : bascule Wi-Fi/LoRa simulee de temps en temps
        self._link_toggle_counter += 1
        if self._link_toggle_counter % 40 == 0:
            name = 'LoRa (secours)' if self.models.telemetry.link_name == 'Wi-Fi' else 'Wi-Fi'
            bars = 2 if 'LoRa' in name else 4
            self.models.telemetry.set_link(name, bars)
            if 'LoRa' in name:
                self.models.log.add(_now(), "Bascule automatique Wi-Fi -> LoRa (perte de signal simulee)", "warn")

        self._tick_ground_robot(dt)

    def _tick_ground_robot(self, dt: float):
        """Fait avancer le second agent (robot terrestre) sur sa patrouille
        carree, independamment du premier agent -- cf. commentaire dans
        __init__. Decharge de batterie et basculement de liaison propres,
        deporte d'un offset temporel pour ne pas tomber en meme temps que
        celui du premier agent (deux liaisons independantes, coherent avec
        le dossier : Wi-Fi/LoRa redondant PAR agent)."""
        self._ground_battery = max(0.0, self._ground_battery - 0.0022)
        gvolts = 9.6 + (self._ground_battery / 100.0) * 3.0
        self.models.ground_robot.set_battery(self._ground_battery, gvolts)

        target = self._ground_patrol[self._ground_wp_idx]
        dx, dy = target[0] - self._ground_x, target[1] - self._ground_y
        dist = math.hypot(dx, dy)
        if dist < 0.08:
            self._ground_wp_idx = (self._ground_wp_idx + 1) % len(self._ground_patrol)
        else:
            speed = 0.28  # m/s, robot terrestre a entrainement differentiel (plus lent que le drone)
            self._ground_heading = math.degrees(math.atan2(dx, dy)) % 360.0
            step = min(speed * dt, dist)
            self._ground_x += dx / dist * step
            self._ground_y += dy / dist * step

        self.models.ground_robot.set_position(self._ground_x, self._ground_y)
        self.models.ground_robot.set_heading(self._ground_heading)

        if self._link_toggle_counter % 55 == 0:
            name = 'LoRa (secours)' if self.models.ground_robot.link_name == 'Wi-Fi' else 'Wi-Fi'
            bars = 2 if 'LoRa' in name else 4
            self.models.ground_robot.set_link(name, bars)
