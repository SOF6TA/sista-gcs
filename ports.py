"""Enumeration reelle des ports serie disponibles (pyserial), utilisee par
les 3 panneaux de maintenance/flashage (Pixhawk, Arduino, Jetson Orin via
console serie de secours). Ne simule RIEN : si aucun port n'est present,
la liste est reellement vide."""
from dataclasses import dataclass
from typing import List

import serial.tools.list_ports


@dataclass
class SerialPortInfo:
    device: str            # ex: /dev/ttyACM0, COM5
    description: str
    hwid: str
    vid: int = None
    pid: int = None


def list_serial_ports() -> List[SerialPortInfo]:
    ports = []
    for p in serial.tools.list_ports.comports():
        ports.append(SerialPortInfo(device=p.device, description=p.description or "?",
                                     hwid=p.hwid or "?", vid=p.vid, pid=p.pid))
    return ports
