"""Fenetre principale : assemble la barre superieure, le bandeau de
telemetrie, la vue principale (carte indoor / carte GPS outdoor / cameras,
selectionnee par le bas de l'ecran), le panneau mission et la barre
inferieure. Bascule entre la source de donnees reelle (rosbridge) et le
simulateur embarque sans redemarrer l'application."""
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget,
                                QSplitter, QTabWidget)
from PySide6.QtCore import Qt

from app.config import ConnectionConfig, load_config, save_config
from app.link_config import LinkConfig, LinkProtocol
from app.data_model import AppModels
from app.data_source import DataSource
from app.data_logger import DataLogger
from app.simulator import SimulatorDataSource
from app.ros_client import RosDataSource
from app.mavlink_client import MavlinkDataSource
from app.widgets.topbar import TopBar
from app.widgets.connection_bar import ConnectionBar
from app.widgets.telemetry_bar import TelemetryBar
from app.widgets.bottombar import BottomBar
from app.widgets.map_widget import MapWidget
from app.widgets.gps_map_widget import create_gps_map_widget
from app.widgets.camera_widget import CameraWidget
from app.widgets.ptz_controls import PtzControls
from app.widgets.mission_panel import MissionPanel
from app.widgets.settings_dialog import SettingsDialog
from app.widgets.history_dialog import HistoryDialog
from app.widgets.guardian_panel import GuardianStationPanel
from app.widgets.cooperation_panel import CooperationPanel
from app.widgets.firmware_panel import FirmwarePanel


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SISTA GCS — pilotage UGV (IndoorNav / OutdoorNav)")
        self.resize(1360, 840)

        self.cfg: ConnectionConfig = load_config()
        self.models = AppModels()
        self.source: DataSource = SimulatorDataSource(self.models)
        # Stockage persistant (SQLite) : journal des operations, telemetrie,
        # missions executees + trajectoire reelle, cartes exportees -- voir
        # app/data_logger.py. Survit a la fermeture de l'application.
        self.data_logger = DataLogger(self.models)

        self.main_tabs = QTabWidget()
        self.setCentralWidget(self.main_tabs)

        pilotage = QWidget()
        self.main_tabs.addTab(pilotage, "🤖 Pilotage")
        outer = QVBoxLayout(pilotage)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.topbar = TopBar(self.models)
        outer.addWidget(self.topbar)
        self.connection_bar = ConnectionBar()
        outer.addWidget(self.connection_bar)
        self.telemetry_bar = TelemetryBar(self.models)
        outer.addWidget(self.telemetry_bar)

        body = QSplitter(Qt.Horizontal)
        outer.addWidget(body, stretch=1)

        self.view_stack = QStackedWidget()
        self.map_widget = MapWidget(self.models)
        self.gps_map_widget = create_gps_map_widget(self.models)
        self.ptz_view = QWidget()
        ptz_layout = QVBoxLayout(self.ptz_view)
        ptz_layout.setContentsMargins(0, 0, 0, 0)
        self.tapo_camera = CameraWidget("Tapo C210 (PTZ)")
        self.ptz_controls = PtzControls()
        ptz_layout.addWidget(self.tapo_camera, stretch=1)
        ptz_layout.addWidget(self.ptz_controls)
        self.front_camera = CameraWidget("RealSense D435i — avant")
        self.back_camera = CameraWidget("Kinect v2 — arriere")

        self.view_stack.addWidget(self.map_widget)       # 0 : carte (indoor ou outdoor selon mode)
        self.view_stack.addWidget(self.ptz_view)          # 1 : PTZ
        self.view_stack.addWidget(self.front_camera)      # 2 : avant
        self.view_stack.addWidget(self.back_camera)       # 3 : arriere
        body.addWidget(self.view_stack)

        self.mission_panel = MissionPanel(self.models)
        body.addWidget(self.mission_panel)
        body.setStretchFactor(0, 4)
        body.setStretchFactor(1, 1)

        self.bottombar = BottomBar()
        outer.addWidget(self.bottombar)

        # Guardian Station : cybersecurite centralisee de la flotte, fusionnee
        # dans SISTA GCS comme second onglet de premier niveau -- voir
        # app/widgets/guardian_panel.py pour l'etat exact de l'implementation
        # (Supervision operationnelle ; les sept autres modules du dossier
        # sont des volets "en construction" explicites, pas de contenu
        # invente a leur place).
        self.guardian_panel = GuardianStationPanel()
        self.main_tabs.addTab(self.guardian_panel, "🔐 Guardian Station")

        # Collaboration air-sol : premier increment de l'adaptation de
        # l'architecture a la cooperation ROS2 air-sol du projet reel --
        # voir app/widgets/cooperation_panel.py pour l'etat honnete de
        # l'implementation (carte fusionnee + demonstration ICP reelles,
        # aucune integration ROS2/capteur reel a ce stade).
        self.cooperation_panel = CooperationPanel(self.models)
        self.main_tabs.addTab(self.cooperation_panel, "🛰 Collaboration Air-Sol")

        # Firmware & maintenance : espace de flashage/maintenance individuel
        # par carte (Pixhawk/PX4, Arduino/AVR, Jetson Orin ou RPi via SSH) --
        # voir app/widgets/firmware_panel.py pour l'etat honnete de
        # l'implementation (protocoles reels, aucun materiel connecte ici).
        self.firmware_panel = FirmwarePanel()
        self.main_tabs.addTab(self.firmware_panel, "🛠 Firmware & Maintenance")

        self._wire_signals()
        self._apply_mode('indoor')
        self.source.connect()

    # ------------------------------------------------------------------ #
    def _wire_signals(self):
        self.topbar.settings_requested.connect(self._open_settings)
        self.topbar.history_requested.connect(self._open_history)
        self.topbar.mode_changed.connect(self._apply_mode)

        self.connection_bar.connect_requested.connect(self._on_connect_requested)
        self.connection_bar.disconnect_requested.connect(self._on_disconnect_requested)
        self.models.telemetry.connection_state_changed.connect(self._on_connection_state_for_connbar)

        self.map_widget.waypoint_added.connect(self._add_waypoint)
        self.map_widget.waypoint_deleted.connect(self._delete_waypoint)
        if hasattr(self.gps_map_widget, "waypoint_added"):
            self.gps_map_widget.waypoint_added.connect(self._add_waypoint)
            self.gps_map_widget.waypoint_deleted.connect(self._delete_waypoint)

        self.mission_panel.waypoint_delete_requested.connect(self._delete_waypoint)
        self.mission_panel.start_requested.connect(lambda: self.source.send_mission_control('start'))
        self.mission_panel.pause_requested.connect(self._on_pause_clicked)
        self.mission_panel.stop_requested.connect(lambda: self.source.send_mission_control('stop'))

        self.bottombar.dock_requested.connect(self.source.send_dock_command)
        self.bottombar.view_changed.connect(self._on_view_changed)
        self.bottombar.export_map_requested.connect(self._export_current_map)
        self.map_widget.export_requested.connect(self._export_current_map)

        self.ptz_controls.ptz_changed.connect(self.source.send_ptz)

        self.models.mission.mission_state_changed.connect(self._on_mission_state)
        self.models.telemetry.connection_state_changed.connect(self._on_connection_state_feedback)

    def _add_waypoint(self, wp):
        self.models.mission.add_waypoint(wp)
        self.source.send_mission(self.models.mission.waypoints)

    def _delete_waypoint(self, index):
        self.models.mission.remove_waypoint(index)
        self.source.send_mission(self.models.mission.waypoints)

    def _on_pause_clicked(self):
        cmd = 'pause' if self.models.mission.state == 'running' else 'start'
        self.source.send_mission_control(cmd)

    def _on_mission_state(self, state):
        labels = {'idle': "Pret — aucune mission active", 'running': "Mission en cours",
                   'paused': "Mission en pause"}
        self.topbar.set_feedback(labels.get(state, state))

    def _on_connection_state_feedback(self, state):
        if state == 'disconnected':
            self.topbar.set_feedback("Deconnecte — verifiez les parametres de connexion")

    def _on_connection_state_for_connbar(self, state):
        # Le simulateur se signale toujours "connecte" (il est utilisable
        # hors ligne par definition) : la Connection Bar ne doit refleter
        # cet etat que pour une VRAIE liaison (rosbridge/MAVLink), sinon elle
        # afficherait "Deconnecter" des le lancement sans que l'utilisateur
        # ait choisi quoi que ce soit -- contraire a l'ergonomie Mission
        # Planner visee (rien n'est connecte tant qu'on n'a pas clique).
        if isinstance(self.source, SimulatorDataSource):
            self.connection_bar.set_connection_state("disconnected")
        else:
            self.connection_bar.set_connection_state(state)

    def _apply_mode(self, mode: str):
        self.source.set_mission_mode(mode)
        self.view_stack.setCurrentWidget(self.map_widget if self.bottombar.views_box.currentIndex() == 0 else
                                          self.view_stack.currentWidget())
        # affiche la carte adaptee au mode quand on est sur la vue "Carte"
        if self.bottombar.views_box.currentIndex() == 0:
            if mode == 'outdoor':
                self._show_gps_map()
            else:
                self.view_stack.setCurrentWidget(self.map_widget)

    def _show_gps_map(self):
        if self.view_stack.indexOf(self.gps_map_widget) == -1:
            self.view_stack.addWidget(self.gps_map_widget)
        self.view_stack.setCurrentWidget(self.gps_map_widget)

    def _on_view_changed(self, view: str):
        if view == 'map':
            if self.models.telemetry.mission_mode == 'outdoor':
                self._show_gps_map()
            else:
                self.view_stack.setCurrentWidget(self.map_widget)
        elif view == 'ptz':
            self.view_stack.setCurrentWidget(self.ptz_view)
            self.tapo_camera.set_source(self.source.camera_stream_url('tapo'), 'tapo')
        elif view == 'front':
            self.view_stack.setCurrentWidget(self.front_camera)
            self.front_camera.set_source(self.source.camera_stream_url('realsense'), 'realsense')
        elif view == 'back':
            self.view_stack.setCurrentWidget(self.back_camera)
            self.back_camera.set_source(self.source.camera_stream_url('kinect'), 'kinect')

    def _open_history(self):
        dlg = HistoryDialog(self.data_logger, self)
        dlg.exec()

    def _export_current_map(self):
        current = self.view_stack.currentWidget()
        pixmap = current.grab()
        path = self.data_logger.export_map(pixmap, self.models.telemetry.mission_mode)
        from datetime import datetime
        self.models.log.add(datetime.now().strftime("%H:%M:%S"), f"Carte exportee : {path.name}", "ok")

    def _open_settings(self):
        dlg = SettingsDialog(self.cfg, self)
        if dlg.exec():
            self.cfg = dlg.result_config()
            save_config(self.cfg)
            if isinstance(self.source, RosDataSource):
                self.source.disconnect()
                self.source = RosDataSource(self.models, self.cfg)
                self.source.connect()

    def _replace_source(self, new_source: DataSource):
        """Remplace self.source par new_source en re-cablant proprement les
        signaux directement connectes a ses methodes. Detache d'abord les
        signaux Qt de l'ANCIENNE source, tant qu'elle est encore vivante : si
        on la remplace avant de detacher, elle perd sa derniere reference
        Python et peut etre detruite alors que ptz_changed/dock_requested
        restent connectes a ses methodes -- PySide6 plante alors (SystemError)
        au prochain disconnect() ou a la destruction differee de l'objet C++."""
        old_source = self.source
        try:
            self.ptz_controls.ptz_changed.disconnect(old_source.send_ptz)
        except (RuntimeError, TypeError):
            pass
        try:
            self.bottombar.dock_requested.disconnect(old_source.send_dock_command)
        except (RuntimeError, TypeError):
            pass
        old_source.disconnect()

        self.source = new_source
        self.ptz_controls.ptz_changed.connect(self.source.send_ptz)
        self.bottombar.dock_requested.connect(self.source.send_dock_command)
        self.source.connect()

    def _on_connect_requested(self, link_cfg: LinkConfig):
        protocol = LinkProtocol(link_cfg.protocol)
        if protocol == LinkProtocol.ROSBRIDGE:
            # La Connection Bar est la source de verite pour l'hote/port
            # rosbridge ; on la synchronise avec la ConnectionConfig existante
            # (qui garde par ailleurs web_video_server et les noms de topics,
            # modifiables via le menu Parametres).
            self.cfg.rosbridge_host = link_cfg.host
            self.cfg.rosbridge_port = link_cfg.net_port
            save_config(self.cfg)
            self._replace_source(RosDataSource(self.models, self.cfg))
        elif protocol == LinkProtocol.MAVLINK:
            self._replace_source(MavlinkDataSource(self.models, link_cfg))
        else:
            # Garde-fou : le bouton Connecter est deja desactive pour les
            # protocoles non implementes (RF RC, EtherNet/IP), mais on
            # n'instancie jamais rien de simule a la place par defaut.
            from datetime import datetime
            self.models.log.add(datetime.now().strftime("%H:%M:%S"),
                                 f"Protocole '{protocol.value}' non implemente -- connexion refusee.", "crit")

    def _on_disconnect_requested(self):
        self._replace_source(SimulatorDataSource(self.models))

    def closeEvent(self, event):
        self.source.disconnect()
        self.data_logger.close()
        super().closeEvent(event)
