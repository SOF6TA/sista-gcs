"""
Source de donnees REELLE : connexion a un serveur rosbridge_suite (ROS2) via
roslibpy. Fonctionne identiquement sur Windows et Ubuntu puisque roslibpy ne
depend d'aucune installation ROS2 locale -- seul le robot/la station sol doit
exposer rosbridge_suite (port 9090 par defaut) et web_video_server (port 8080
par defaut, pour les flux camera MJPEG).

Topics et services utilises : voir le document ICD du projet
(packages ugv_bringup / ugv_drive / ugv_navigation). Deux ajouts cote robot
sont necessaires pour piloter integralement depuis cette application
(voir mission_relay_node.py et tapo_ptz_bridge_node.py, livres a part) :
  - /mission/waypoints      (geometry_msgs/PoseArray)   -> Nav2 FollowWaypoints
  - /mission/control        (std_msgs/String)            -> start|pause|stop
  - /tapo_c210/ptz_cmd      (std_msgs/Float32MultiArray) -> [pan, tilt, zoom]
"""
import logging
import threading
from datetime import datetime
from typing import List

import roslibpy
from roslibpy.core import RosTimeoutError

from app.config import ConnectionConfig
from app.data_model import AppModels, Waypoint, OccupancyGridData
from app.data_source import DataSource

log = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now().strftime("%H:%M:%S")


class RosDataSource(DataSource):
    def __init__(self, models: AppModels, cfg: ConnectionConfig):
        super().__init__(models)
        self.cfg = cfg
        self.ros: roslibpy.Ros | None = None
        self._subs: list[roslibpy.Topic] = []
        self._pub_cmd_vel: roslibpy.Topic | None = None
        self._pub_waypoints: roslibpy.Topic | None = None
        self._pub_mission_ctrl: roslibpy.Topic | None = None
        self._pub_ptz: roslibpy.Topic | None = None

    # ------------------------------------------------------------------ #
    def connect(self) -> None:
        self.models.telemetry.set_connection_state("connecting")
        self.ros = roslibpy.Ros(host=self.cfg.rosbridge_host, port=self.cfg.rosbridge_port)
        self.ros.on_ready(self._on_ready)
        self.ros.on('error', lambda e: self._on_error(e))
        self.ros.on('close', lambda *_: self._on_close())
        # roslibpy.Ros.run() demarre bien la boucle reseau dans un thread
        # interne (non bloquant), MAIS elle attend ensuite elle-meme la
        # connexion (jusqu'a 10s par defaut) et leve RosTimeoutError en cas
        # d'echec -- donc l'appeler directement ici gelerait toute l'IHM Qt
        # et ferait planter l'appli si rosbridge est injoignable. On lance
        # cet appel bloquant dans un thread dedie ; les callbacks on_ready/
        # on_error/on_close ci-dessus restent le chemin normal de mise a
        # jour de l'etat (thread-safe via les signaux Qt du modele), et ce
        # thread se contente de logguer un echec de connexion proprement.
        def _run_blocking():
            try:
                self.ros.run()
            except RosTimeoutError:
                self.models.telemetry.set_connection_state("disconnected")
                self.models.log.add(
                    _now(),
                    f"Impossible de joindre rosbridge {self.cfg.rosbridge_host}:{self.cfg.rosbridge_port} (timeout)",
                    "crit")
            except Exception as exc:  # defense en profondeur : ne jamais remonter dans le thread Qt
                self.models.telemetry.set_connection_state("disconnected")
                self.models.log.add(_now(), f"Erreur de connexion rosbridge : {exc}", "crit")

        threading.Thread(target=_run_blocking, name="rosbridge-connect", daemon=True).start()

    def disconnect(self) -> None:
        for sub in self._subs:
            try:
                sub.unsubscribe()
            except Exception:
                pass
        self._subs.clear()
        if self.ros is not None:
            try:
                self.ros.close()
            except Exception:
                pass
        self.models.telemetry.set_connection_state("disconnected")

    # ------------------------------------------------------------------ #
    def _on_ready(self):
        self.models.telemetry.set_connection_state("connected")
        self.models.log.add(_now(), f"Connecte a rosbridge {self.cfg.rosbridge_host}:{self.cfg.rosbridge_port}", "ok")
        self._subscribe_all()
        self._advertise_all()

    def _on_error(self, error):
        self.models.telemetry.set_connection_state("disconnected")
        self.models.log.add(_now(), f"Erreur rosbridge : {error}", "crit")

    def _on_close(self):
        self.models.telemetry.set_connection_state("disconnected")
        self.models.log.add(_now(), "Connexion rosbridge fermee", "warn")

    # ------------------------------------------------------------------ #
    def _subscribe_all(self):
        assert self.ros is not None

        battery = roslibpy.Topic(self.ros, '/battery_state', 'sensor_msgs/BatteryState')
        battery.subscribe(self._on_battery)
        self._subs.append(battery)

        gps = roslibpy.Topic(self.ros, '/mavros/global_position/global', 'sensor_msgs/NavSatFix')
        gps.subscribe(self._on_gps)
        self._subs.append(gps)

        mavros_state = roslibpy.Topic(self.ros, '/mavros/state', 'mavros_msgs/State')
        mavros_state.subscribe(self._on_mavros_state)
        self._subs.append(mavros_state)

        odom = roslibpy.Topic(self.ros, '/odom', 'nav_msgs/Odometry')
        odom.subscribe(self._on_odom)
        self._subs.append(odom)

        occ_map = roslibpy.Topic(self.ros, '/map', 'nav_msgs/OccupancyGrid')
        occ_map.subscribe(self._on_map)
        self._subs.append(occ_map)

        mission_fb = roslibpy.Topic(self.ros, '/mission/feedback', 'std_msgs/String')
        mission_fb.subscribe(self._on_mission_feedback)
        self._subs.append(mission_fb)

    def _advertise_all(self):
        assert self.ros is not None
        self._pub_cmd_vel = roslibpy.Topic(self.ros, self.cfg.cmd_vel_topic, 'geometry_msgs/Twist')
        self._pub_cmd_vel.advertise()
        self._pub_waypoints = roslibpy.Topic(self.ros, self.cfg.mission_waypoints_topic, 'geometry_msgs/PoseArray')
        self._pub_waypoints.advertise()
        self._pub_mission_ctrl = roslibpy.Topic(self.ros, self.cfg.mission_control_topic, 'std_msgs/String')
        self._pub_mission_ctrl.advertise()
        self._pub_ptz = roslibpy.Topic(self.ros, self.cfg.tapo_ptz_topic, 'std_msgs/Float32MultiArray')
        self._pub_ptz.advertise()

    # ------------------------------ callbacks -------------------------- #
    def _on_battery(self, msg):
        pct = float(msg.get('percentage', 0.0)) * 100.0
        volts = float(msg.get('voltage', 0.0))
        self.models.telemetry.set_battery(pct, volts)

    def _on_gps(self, msg):
        lat = float(msg.get('latitude', 0.0))
        lon = float(msg.get('longitude', 0.0))
        self.models.telemetry.set_position(lon, lat)
        # Classification du fix a partir de sensor_msgs/NavSatStatus.status :
        # -1 = pas de fix, 0 = fix simple (SPP), 1 = SBAS, 2 = GBAS (assimile RTK).
        # A affiner avec /mavros/gpsstatus/gps1/raw (mavros_msgs/GPSRAW.fix_type)
        # pour distinguer RTK Float / RTK Fixed sur le Pixhawk reel.
        status = int(msg.get('status', {}).get('status', -1))
        fix = {-1: 'none', 0: 'spp', 1: 'sbas', 2: 'rtk'}.get(status, 'none')
        self.models.telemetry.set_gps_fix(fix)

    def _on_mavros_state(self, msg):
        mode = msg.get('mode', 'MANUAL')
        armed = bool(msg.get('armed', False))
        self.models.telemetry.set_mavros_state(mode, armed)

    def _on_odom(self, msg):
        pos = msg.get('pose', {}).get('pose', {}).get('position', {})
        orient = msg.get('pose', {}).get('pose', {}).get('orientation', {})
        if self.models.telemetry.mission_mode == 'indoor':
            self.models.telemetry.set_position(float(pos.get('x', 0.0)), float(pos.get('y', 0.0)))
        heading_deg = _quaternion_yaw_deg(orient)
        self.models.telemetry.set_heading(heading_deg)

    def _on_map(self, msg):
        info = msg.get('info', {})
        grid = OccupancyGridData(
            width=int(info.get('width', 0)),
            height=int(info.get('height', 0)),
            resolution=float(info.get('resolution', 0.05)),
            origin_x=float(info.get('origin', {}).get('position', {}).get('x', 0.0)),
            origin_y=float(info.get('origin', {}).get('position', {}).get('y', 0.0)),
            data=bytes((v + 1) & 0xFF for v in msg.get('data', [])),  # -1..100 -> 0..101
        )
        self.models.occupancy_map.set_grid(grid)

    def _on_mission_feedback(self, msg):
        try:
            import json
            payload = json.loads(msg.get('data', '{}'))
        except Exception:
            return
        if 'progress' in payload:
            self.models.mission.set_progress(float(payload['progress']))
        if 'current_index' in payload:
            self.models.mission.set_current_index(int(payload['current_index']))
        if 'state' in payload:
            self.models.mission.set_state(payload['state'])

    # ------------------------------ commandes --------------------------- #
    def set_mission_mode(self, mode: str) -> None:
        if self.ros is None or not self.ros.is_connected:
            self.models.log.add(_now(), "set_mission_mode ignore : non connecte", "warn")
            return
        service = roslibpy.Service(self.ros, '/mode_switch_node/set_parameters', 'rcl_interfaces/srv/SetParameters')
        request = roslibpy.ServiceRequest({
            'parameters': [{
                'name': 'mission_mode',
                'value': {'type': 4, 'string_value': mode},  # type 4 = PARAMETER_STRING (rcl_interfaces/ParameterType)
            }]
        })

        def _done(result):
            self.models.telemetry.set_mission_mode(mode)
            self.models.log.add(_now(), f"mission_mode -> {mode} (confirme par le robot)", "ok")

        def _fail(error):
            self.models.log.add(_now(), f"Echec changement de mode : {error}", "crit")

        service.call(request, _done, _fail)

    def send_mission(self, waypoints: List[Waypoint]) -> None:
        if self._pub_waypoints is None:
            return
        poses = [{
            'position': {'x': wp.x, 'y': wp.y, 'z': 0.0},
            'orientation': {'x': 0.0, 'y': 0.0, 'z': 0.0, 'w': 1.0},
        } for wp in waypoints]
        self._pub_waypoints.publish(roslibpy.Message({
            'header': {'frame_id': 'map'},
            'poses': poses,
        }))
        self.models.mission.set_waypoints(waypoints)
        self.models.log.add(_now(), f"{len(waypoints)} point(s) de passage envoyes au robot", "ok")

    def send_mission_control(self, command: str) -> None:
        if self._pub_mission_ctrl is None:
            return
        self._pub_mission_ctrl.publish(roslibpy.Message({'data': command}))
        self.models.log.add(_now(), f"Commande de mission envoyee : {command}", "ok")

    def send_cmd_vel(self, linear: float, angular: float) -> None:
        if self._pub_cmd_vel is None:
            return
        self._pub_cmd_vel.publish(roslibpy.Message({
            'linear': {'x': linear, 'y': 0.0, 'z': 0.0},
            'angular': {'x': 0.0, 'y': 0.0, 'z': angular},
        }))

    def send_ptz(self, pan: float, tilt: float, zoom: float) -> None:
        if self._pub_ptz is None:
            return
        self._pub_ptz.publish(roslibpy.Message({'data': [pan, tilt, zoom], 'layout': {'dim': [], 'data_offset': 0}}))

    def send_dock_command(self, dock: bool) -> None:
        self.send_mission_control('dock' if dock else 'undock')
        self.models.telemetry.set_docked(dock)

    def camera_stream_url(self, camera: str) -> str:
        topic = {
            'tapo': '/tapo_c210/image_raw',
            'realsense': '/camera/color/image_raw',
            'kinect': '/kinect2/qhd/image_color_rect',
        }.get(camera, '/camera/color/image_raw')
        return (f"http://{self.cfg.web_video_server_host}:{self.cfg.web_video_server_port}"
                f"/stream?topic={topic}&type=mjpeg&quality=70")


def _quaternion_yaw_deg(q: dict) -> float:
    """Cap (yaw) en degres, convention ROS (0 = axe X du repere, ici assimile
    au Nord pour l'affichage). Formule standard quaternion -> yaw."""
    import math
    x, y, z, w = q.get('x', 0.0), q.get('y', 0.0), q.get('z', 0.0), q.get('w', 1.0)
    siny_cosp = 2 * (w * z + x * y)
    cosy_cosp = 1 - 2 * (y * y + z * z)
    yaw = math.degrees(math.atan2(siny_cosp, cosy_cosp))
    return (90.0 - yaw) % 360.0  # yaw ROS (0=Est, CCW) -> cap boussole (0=Nord, CW)
