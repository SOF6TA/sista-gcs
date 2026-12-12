"""
Configuration de la LIAISON physique GCS <-> robot (type de connexion, port,
protocole, debit), inspiree de la barre de connexion de Mission Planner.

Important, a lire avant d'etendre ce module : ce gestionnaire de liaison est
distinct de la connexion applicative deja en place (RosDataSource via
rosbridge). Il permet de choisir ENTRE PLUSIEURS supports physiques/protocoles
possibles pour parler au robot :

  Type de liaison      Support physique        Protocole(s) disponibles
  --------------------  -----------------------  ------------------------------
  TCP/IP                Wi-Fi ou Ethernet RJ45   rosbridge (deja implemente,
                                                  topics ROS2 complets) ou
                                                  MAVLink direct (pymavlink)
  UDP                    Wi-Fi ou Ethernet RJ45   MAVLink direct
  USB (serie)            Cable USB direct         MAVLink direct (connexion
                                                  filaire a la Pixhawk, typique
                                                  en banc d'essai/atelier)
  LoRa                   Radio longue portee,     MAVLink direct (le module
                         presentee en port serie  LoRa agit comme un modem
                         (telemetrie radio type    serie transparent -- c'est
                         SiK/RFD900 ou LoRa pur)   la facon standard dont
                                                  ArduPilot utilise une
                                                  radio longue portee)
  XBee                   Radio courte/moyenne      MAVLink direct (meme
                         portee, port serie        principe que LoRa)
  RF RC (manette)         Recepteur RC USB (HID)    NON IMPLEMENTE ICI --
                                                  voir app/rc_input.py :
                                                  necessite une bibliotheque
                                                  de lecture manette/joystick
                                                  (SDL/evdev) non testable
                                                  dans cet environnement de
                                                  developpement ; le point
                                                  d'extension est prepare et
                                                  documente, pas fabrique.
  Ethernet/IP (CIP)       Ethernet RJ45            NON IMPLEMENTE ICI -- le
                                                  protocole industriel
                                                  EtherNet/IP (CIP, utilise
                                                  avec des automates type
                                                  Allen-Bradley) est un
                                                  sous-systeme distinct,
                                                  pertinent pour une future
                                                  integration AutoElec/SCADA
                                                  (station d'accostage,
                                                  actionneurs industriels),
                                                  pas pour piloter le robot
                                                  lui-meme. Signale et
                                                  selectionnable dans l'IHM,
                                                  mais explicitement desactive
                                                  tant qu'il n'est pas
                                                  specifie et implemente.

Hypothese importante a documenter cote utilisateur : MAVLink/Pixhawk ne
concerne QUE la chaine OUTDOOR (mavros -> Pixhawk -> ArduRover -> Sabertooth,
cf. ICD). La chaine INDOOR (Arduino Mega + 4x L298N) ne parle pas MAVLink :
elle n'est joignable que via ROS2/rosbridge (deja implemente) ou une liaison
serie dediee et distincte vers l'Arduino, hors du perimetre MAVLink demande
ici. Une connexion MAVLink directe pilote donc le robot en mode OUTDOOR
uniquement -- la Connection Bar le rappelle a l'ecran.
"""
from dataclasses import dataclass, asdict
from enum import Enum

from PySide6.QtCore import QSettings

from app.config import ORG_NAME, APP_NAME


class LinkType(str, Enum):
    TCP = "tcp"
    UDP = "udp"
    USB = "usb"
    LORA = "lora"
    XBEE = "xbee"
    RF_RC = "rf_rc"
    ETHERNET_IP = "ethernet_ip"


class LinkProtocol(str, Enum):
    ROSBRIDGE = "rosbridge"
    MAVLINK = "mavlink"
    RC_MANUAL = "rc_manual"          # non implemente (voir module docstring)
    ETHERNET_IP_CIP = "ethernet_ip_cip"  # non implemente (voir module docstring)


# Protocoles valides pour chaque type de liaison (pilote le contenu du
# combo "Protocole" dans la Connection Bar selon le type choisi).
PROTOCOLS_FOR_LINK = {
    LinkType.TCP: [LinkProtocol.ROSBRIDGE, LinkProtocol.MAVLINK],
    LinkType.UDP: [LinkProtocol.MAVLINK],
    LinkType.USB: [LinkProtocol.MAVLINK],
    LinkType.LORA: [LinkProtocol.MAVLINK],
    LinkType.XBEE: [LinkProtocol.MAVLINK],
    LinkType.RF_RC: [LinkProtocol.RC_MANUAL],
    LinkType.ETHERNET_IP: [LinkProtocol.ETHERNET_IP_CIP],
}

# Debits serie par defaut, par type de liaison -- valeurs usuelles mais a
# confirmer sur le materiel reel (chaque radio/firmware peut etre configure
# differemment) :
#   - USB direct Pixhawk : 115200 (standard ArduPilot/MAVProxy)
#   - LoRa (radio telemetrie type SiK/RFD900)   : 57600 (defaut SiK historique)
#   - XBee                                      : 9600 (defaut usine XBee,
#                                                  souvent reconfigure a
#                                                  115200 -- A VERIFIER)
DEFAULT_BAUD = {
    LinkType.USB: 115200,
    LinkType.LORA: 57600,
    LinkType.XBEE: 9600,
}

BAUD_CHOICES = [4800, 9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600]

LINK_TYPE_LABELS = {
    LinkType.TCP: "TCP/IP (Wi-Fi / Ethernet)",
    LinkType.UDP: "UDP (Wi-Fi / Ethernet)",
    LinkType.USB: "USB (serie direct)",
    LinkType.LORA: "Radio LoRa (serie)",
    LinkType.XBEE: "Radio XBee (serie)",
    LinkType.RF_RC: "RF RC — manette (non implemente)",
    LinkType.ETHERNET_IP: "Ethernet/IP industriel CIP (non implemente)",
}

PROTOCOL_LABELS = {
    LinkProtocol.ROSBRIDGE: "rosbridge (topics ROS2 complets)",
    LinkProtocol.MAVLINK: "MAVLink (direct Pixhawk/ArduRover — outdoor uniquement)",
    LinkProtocol.RC_MANUAL: "Manette RC (non implemente)",
    LinkProtocol.ETHERNET_IP_CIP: "CIP / EtherNet-IP (non implemente)",
}

IMPLEMENTED_PROTOCOLS = {LinkProtocol.ROSBRIDGE, LinkProtocol.MAVLINK}


@dataclass
class LinkConfig:
    link_type: str = LinkType.TCP.value
    protocol: str = LinkProtocol.ROSBRIDGE.value
    host: str = "192.168.1.10"
    net_port: int = 9090             # port TCP/UDP
    serial_port: str = ""            # ex. /dev/ttyUSB0, COM5 -- vide = a choisir
    baudrate: int = 115200
    source_system_id: int = 255      # identifiant MAVLink du GCS (convention standard)


def load_link_config() -> LinkConfig:
    s = QSettings(ORG_NAME, APP_NAME)
    s.beginGroup("link")
    cfg = LinkConfig()
    for field_name in cfg.__dataclass_fields__:
        default = getattr(cfg, field_name)
        value = s.value(field_name, default)
        if isinstance(default, int) and not isinstance(value, int):
            try:
                value = int(value)
            except (TypeError, ValueError):
                value = default
        setattr(cfg, field_name, value)
    s.endGroup()
    return cfg


def save_link_config(cfg: LinkConfig) -> None:
    s = QSettings(ORG_NAME, APP_NAME)
    s.beginGroup("link")
    for field_name, value in asdict(cfg).items():
        s.setValue(field_name, value)
    s.endGroup()
    s.sync()


def list_serial_ports() -> list[str]:
    """Enumere les ports serie disponibles (USB/LoRa/XBee apparaissent tous
    comme des ports serie standards cote systeme d'exploitation)."""
    try:
        from serial.tools import list_ports
        return [p.device for p in list_ports.comports()]
    except Exception:
        return []


def mavlink_connection_string(cfg: LinkConfig) -> str:
    """Construit la chaine de connexion attendue par pymavlink.mavutil
    (mavutil.mavlink_connection(...)) a partir de la configuration de
    liaison choisie dans l'IHM."""
    if cfg.link_type == LinkType.TCP.value:
        return f"tcp:{cfg.host}:{cfg.net_port}"
    if cfg.link_type == LinkType.UDP.value:
        # 'udpin' = le GCS ecoute (cas le plus courant : radio/robot nous
        # envoie ses trames sans connexion prealable). A changer en 'udpout'
        # si le dispositif distant attend au contraire que le GCS se connecte.
        return f"udpin:0.0.0.0:{cfg.net_port}"
    # USB / LoRa / XBee : tous presentes comme un port serie standard
    return f"{cfg.serial_port}"
