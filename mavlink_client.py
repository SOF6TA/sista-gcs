"""
Source de donnees REELLE, protocole MAVLink direct (pymavlink), pour une
liaison TCP / UDP / serie (USB, LoRa, XBee) choisie dans la Connection Bar.

A la difference de RosDataSource (qui parle a rosbridge et recoit donc les
topics mavros DEJA relayes par ROS2, chaines indoor ET outdoor confondues),
ce client parle MAVLink NU, directement a la carte de vol. Consequence
d'ingenierie importante, affichee dans l'IHM (ConnectionBar) et non
seulement en commentaire : cette liaison ne couvre QUE la chaine OUTDOOR
(Pixhawk/ArduRover). La chaine indoor (Arduino Mega + L298N) ne parle pas
MAVLink -- elle reste uniquement accessible via rosbridge.

Avantage reel de ce protocole par rapport a rosbridge : fonctionne SANS
aucune brique ROS2/rosbridge_suite operationnelle a bord (utile en atelier,
banc d'essai, ou secours si la pile ROS2 est down mais que le pilote de vol
repond encore), et permet d'exploiter directement GPS_RAW_INT.fix_type pour
distinguer proprement RTK Float/Fixed -- point que l'ICD signalait comme
approximation a corriger sur le chemin rosbridge/mavros.
"""
import logging
import threading
import time
from datetime import datetime
from typing import List

from pymavlink import mavutil

from app.data_model import AppModels, Waypoint
from app.data_source import DataSource
from app.link_config import LinkConfig, mavlink_connection_string

log = logging.getLogger(__name__)

# Fix GPS MAVLink (GPS_RAW_INT.fix_type) -> categories internes de l'IHM.
# Correspondance standard MAVLink (GPS_FIX_TYPE) :
#   0 NO_GPS, 1 NO_FIX, 2 FIX_2D, 3 FIX_3D, 4 DGPS, 5 RTK_FLOAT, 6 RTK_FIXED
# On distingue bien RTK (5/6) du reste ici, correction du point ouvert signale
# dans l'ICD pour le chemin rosbridge/mavros (status NavSatFix trop pauvre).
_GPS_FIX_MAP = {0: 'none', 1: 'none', 2: 'spp', 3: 'spp', 4: 'sbas', 5: 'rtk', 6: 'rtk'}

# Modes ArduRover les plus courants (HEARTBEAT.custom_mode). Liste non
# exhaustive -- a completer si le firmware embarque utilise d'autres modes ;
# un mode absent de cette table s'affiche comme "MODE_<n>" plutot que
# d'inventer un libelle.
_ARDUROVER_MODES = {
    0: "MANUAL", 1: "ACRO", 3: "STEERING", 4: "HOLD", 5: "LOITER",
    6: "FOLLOW", 7: "SIMPLE", 10: "AUTO", 11: "RTL", 12: "SMART_RTL",
    15: "GUIDED", 16: "INITIALISING",
}


def _now() -> str:
    return datetime.now().strftime("%H:%M:%S")


class MavlinkDataSource(DataSource):
    def __init__(self, models: AppModels, cfg: LinkConfig):
        super().__init__(models)
        self.cfg = cfg
        self.conn = None
        self._stop_event = threading.Event()
        self._reader_thread: threading.Thread | None = None
        self._armed = False
        self._mode_name = "MANUAL"

        self.models.log.add(
            _now(),
            "Liaison MAVLink directe : ne couvre que la chaine OUTDOOR "
            "(Pixhawk/ArduRover). La chaine indoor necessite rosbridge.",
            "warn")

    # ------------------------------------------------------------------ #
    def connect(self) -> None:
        self.models.telemetry.set_connection_state("connecting")
        self._stop_event.clear()
        conn_string = mavlink_connection_string(self.cfg)

        def _run():
            try:
                kwargs = {}
                if self.cfg.link_type in ("usb", "lora", "xbee"):
                    kwargs["baud"] = self.cfg.baudrate
                kwargs["source_system"] = self.cfg.source_system_id
                self.conn = mavutil.mavlink_connection(conn_string, **kwargs)
                # Attend le premier HEARTBEAT pour confirmer la connexion
                # (comportement standard MAVLink/Mission Planner).
                hb = self.conn.wait_heartbeat(timeout=10)
                if hb is None:
                    self.models.telemetry.set_connection_state("disconnected")
                    self.models.log.add(_now(), f"Aucun HEARTBEAT MAVLink recu sur {conn_string} (timeout)", "crit")
                    return
                self.models.telemetry.set_connection_state("connected")
                self.models.telemetry.set_link(
                    {"tcp": "Ethernet/Wi-Fi", "udp": "Ethernet/Wi-Fi", "usb": "USB",
                     "lora": "LoRa", "xbee": "XBee"}.get(self.cfg.link_type, self.cfg.link_type), 4)
                self.models.log.add(_now(), f"HEARTBEAT MAVLink recu ({conn_string}) -- liaison etablie", "ok")
                self._read_loop()
            except Exception as exc:
                self.models.telemetry.set_connection_state("disconnected")
                self.models.log.add(_now(), f"Erreur de connexion MAVLink ({conn_string}) : {exc}", "crit")

        self._reader_thread = threading.Thread(target=_run, name="mavlink-reader", daemon=True)
        self._reader_thread.start()

    def disconnect(self) -> None:
        self._stop_event.set()
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None
        self.models.telemetry.set_connection_state("disconnected")

    # ------------------------------------------------------------------ #
    def _read_loop(self):
        while not self._stop_event.is_set():
            try:
                msg = self.conn.recv_match(blocking=True, timeout=1.0)
            except Exception as exc:
                self.models.log.add(_now(), f"Liaison MAVLink interrompue : {exc}", "crit")
                self.models.telemetry.set_connection_state("disconnected")
                return
            if msg is None:
                continue
            self._dispatch(msg)
        self.models.telemetry.set_connection_state("disconnected")

    def _dispatch(self, msg):
        t = msg.get_type()
        if t == 'HEARTBEAT':
            self._armed = bool(msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
            self._mode_name = _ARDUROVER_MODES.get(msg.custom_mode, f"MODE_{msg.custom_mode}")
            self.models.telemetry.set_mavros_state(self._mode_name, self._armed)
        elif t == 'GLOBAL_POSITION_INT':
            lat = msg.lat / 1e7
            lon = msg.lon / 1e7
            self.models.telemetry.set_position(lon, lat)
            if msg.hdg != 65535:  # 65535 = cap inconnu (convention MAVLink)
                self.models.telemetry.set_heading(msg.hdg / 100.0)
        elif t == 'GPS_RAW_INT':
            fix = _GPS_FIX_MAP.get(msg.fix_type, 'none')
            self.models.telemetry.set_gps_fix(fix)
        elif t == 'SYS_STATUS':
            pct = float(msg.battery_remaining) if msg.battery_remaining >= 0 else 0.0
            volts = msg.voltage_battery / 1000.0 if msg.voltage_battery != 65535 else 0.0
            self.models.telemetry.set_battery(pct, volts)

    # ------------------------------ commandes --------------------------- #
    def set_mission_mode(self, mode: str) -> None:
        if mode == 'indoor':
            self.models.log.add(
                _now(),
                "Mode indoor demande sur une liaison MAVLink directe : sans effet "
                "(l'Arduino/L298N n'est pas joignable en MAVLink, utilisez rosbridge).",
                "warn")
            return
        self.models.telemetry.set_mission_mode(mode)

    def send_mission(self, waypoints: List[Waypoint]) -> None:
        # Envoi des points de passage via le protocole mission MAVLink
        # (MISSION_COUNT / MISSION_ITEM_INT) -- sequence standard, non
        # encore cablee ici (necessite la gestion complete du handshake
        # MISSION_REQUEST par item) : TODO documente plutot que simule.
        if self.conn is None:
            return
        self.models.log.add(
            _now(),
            f"{len(waypoints)} point(s) recu(s) -- envoi de mission MAVLink "
            "(MISSION_ITEM_INT) non encore implemente dans ce client, TODO.",
            "warn")

    def send_mission_control(self, command: str) -> None:
        if self.conn is None:
            return
        # start/stop -> armement + mode AUTO/HOLD (correspondance ArduRover
        # standard) ; pause n'existe pas nativement, approxime par HOLD.
        mode_map = {'start': 'AUTO', 'pause': 'HOLD', 'stop': 'HOLD'}
        target = mode_map.get(command)
        if target is None:
            return
        try:
            mode_id = self.conn.mode_mapping().get(target)
            if mode_id is not None:
                self.conn.set_mode(mode_id)
        except Exception as exc:
            self.models.log.add(_now(), f"Erreur changement de mode MAVLink : {exc}", "crit")

    def send_cmd_vel(self, linear: float, angular: float) -> None:
        if self.conn is None:
            return
        try:
            # MANUAL_CONTROL : x = avance/recule, z utilise ici pour la
            # rotation (convention simplifiee propre a ce pont ; a aligner
            # avec le mapping RC reel du rover si different).
            x = int(max(-1000, min(1000, linear * 1000)))
            r = int(max(-1000, min(1000, angular * 1000)))
            self.conn.mav.manual_control_send(self.conn.target_system, x, 0, 0, r, 0)
        except Exception as exc:
            self.models.log.add(_now(), f"Erreur envoi commande vitesse MAVLink : {exc}", "crit")

    def send_ptz(self, pan: float, tilt: float, zoom: float) -> None:
        # Le PTZ Tapo C210 ne fait pas partie du protocole MAVLink (c'est un
        # peripherique IP independant, cf. tapo_ptz_bridge_node cote ROS2) :
        # sans effet sur cette liaison, delibere et non une omission.
        pass

    def send_dock_command(self, dock: bool) -> None:
        self.models.log.add(
            _now(), "Accostage non specifie au niveau MAVLink (sous-systeme non defini).", "warn")

    def camera_stream_url(self, camera: str) -> str:
        # Les flux camera restent servis par web_video_server (HTTP), hors
        # protocole MAVLink : reutilise la meme convention sim:// en secours
        # si aucune configuration reseau n'est disponible sur cette liaison.
        return f"sim://{camera}"
