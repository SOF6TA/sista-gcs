"""
Configuration persistante de l'application (hote rosbridge, web_video_server,
mode de mission par defaut). Stockee via QSettings (registre Windows /
~/.config sur Ubuntu) -- aucune dependance externe.
"""
from dataclasses import dataclass, asdict
from PySide6.QtCore import QSettings

ORG_NAME = "SISTA_ROBOTIC_DZ"
APP_NAME = "SISTA_GCS"


@dataclass
class ConnectionConfig:
    rosbridge_host: str = "192.168.1.10"
    rosbridge_port: int = 9090
    web_video_server_host: str = "192.168.1.10"
    web_video_server_port: int = 8080
    mission_mode_default: str = "indoor"   # indoor | outdoor
    tapo_ptz_topic: str = "/tapo_c210/ptz_cmd"
    mission_waypoints_topic: str = "/mission/waypoints"
    mission_control_topic: str = "/mission/control"
    cmd_vel_topic: str = "/cmd_vel"


def load_config() -> ConnectionConfig:
    s = QSettings(ORG_NAME, APP_NAME)
    cfg = ConnectionConfig()
    for field_name in cfg.__dataclass_fields__:
        default = getattr(cfg, field_name)
        value = s.value(field_name, default)
        # QSettings renvoie tout en str sur certaines plateformes : reconvertir
        if isinstance(default, int) and not isinstance(value, int):
            try:
                value = int(value)
            except (TypeError, ValueError):
                value = default
        setattr(cfg, field_name, value)
    return cfg


def save_config(cfg: ConnectionConfig) -> None:
    s = QSettings(ORG_NAME, APP_NAME)
    for field_name, value in asdict(cfg).items():
        s.setValue(field_name, value)
    s.sync()
