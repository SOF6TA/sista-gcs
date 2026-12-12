"""
Outils de maintenance pour Jetson Orin (Raspberry Pi 5 est en realite le
compute du dossier Canevas-label-Projet-Innovant pour ce projet -- ce module
reste nomme "jetson_tools" car genereique a tout compute Linux embarque
joignable par SSH ; voir commentaire dans firmware_panel.py).

Contrairement a Pixhawk/Arduino, un Jetson (ou un Raspberry Pi) ne se
"flashe" pas via un simple protocole serie point-a-point depuis ce poste :
l'imagage initial se fait via NVIDIA SDK Manager (ou balenaEtcher/rpi-imager
pour un Raspberry Pi), un outil externe hors du perimetre de ce GCS. Ce que
ce module fait REELLEMENT :
  1. Detection USB reelle d'un compute en mode "recovery" (subprocess lsusb,
     recherche du vendor ID NVIDIA 0x0955) -- rapporte honnêtement "aucun
     peripherique" si rien n'est branche (cas de cette session).
  2. Verification de sante reelle par SSH (sous-processus ssh en mode
     batch, sans invite de mot de passe) : uptime, espace disque, version
     L4T/Raspberry Pi OS -- interroge une VRAIE machine si une adresse est
     fournie et joignable ; echoue honnêtement sinon (pas de valeurs
     inventees).
"""
import re
import subprocess
from dataclasses import dataclass, field
from typing import List, Optional

NVIDIA_USB_VENDOR_ID = "0955"


@dataclass
class UsbRecoveryDevice:
    vendor_id: str
    product_id: str
    description: str


@dataclass
class HealthCheckResult:
    reachable: bool
    detail: str
    uptime: Optional[str] = None
    disk_free: Optional[str] = None
    os_release: Optional[str] = None
    raw_lines: List[str] = field(default_factory=list)


def detect_usb_recovery_devices(timeout_s: float = 3.0) -> List[UsbRecoveryDevice]:
    """Liste reellement les peripheriques USB presents (lsusb) et filtre sur
    le vendor ID NVIDIA -- un Jetson en mode recovery (bouton FC/REC maintenu
    au demarrage) apparait avec ce vendor ID. Retourne une liste VIDE,
    honnêtement, si lsusb n'est pas disponible ou si rien ne correspond
    (cas attendu dans cette session : aucun materiel connecte)."""
    try:
        result = subprocess.run(["lsusb"], capture_output=True, text=True, timeout=timeout_s)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []

    devices = []
    for line in result.stdout.splitlines():
        m = re.search(r"ID\s+([0-9a-fA-F]{4}):([0-9a-fA-F]{4})\s*(.*)", line)
        if m and m.group(1).lower() == NVIDIA_USB_VENDOR_ID:
            devices.append(UsbRecoveryDevice(vendor_id=m.group(1), product_id=m.group(2),
                                              description=m.group(3).strip() or "NVIDIA (mode recovery)"))
    return devices


def ssh_health_check(host: str, user: str = "ubuntu", timeout_s: float = 5.0) -> HealthCheckResult:
    """Interroge reellement une machine par SSH (BatchMode=yes : n'attend
    jamais de mot de passe, echoue proprement si la cle n'est pas deja
    autorisee). Une seule commande combinee pour limiter les allers-retours.
    Ne fabrique AUCUNE valeur si la machine n'est pas joignable."""
    remote_cmd = (
        "echo ---UPTIME---; uptime -p 2>/dev/null || uptime; "
        "echo ---DISK---; df -h / 2>/dev/null | tail -n1; "
        "echo ---RELEASE---; "
        "(cat /etc/nv_tegra_release 2>/dev/null) || (cat /etc/os-release 2>/dev/null | head -n2)"
    )
    try:
        result = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={int(timeout_s)}",
             "-o", "StrictHostKeyChecking=accept-new", f"{user}@{host}", remote_cmd],
            capture_output=True, text=True, timeout=timeout_s + 3.0)
    except FileNotFoundError:
        return HealthCheckResult(False, "client ssh introuvable sur ce poste")
    except subprocess.TimeoutExpired:
        return HealthCheckResult(False, f"delai depasse en joignant {user}@{host}")

    if result.returncode != 0:
        detail = result.stderr.strip().splitlines()[-1] if result.stderr.strip() else \
            f"code de sortie ssh {result.returncode}"
        return HealthCheckResult(False, f"connexion SSH echouee : {detail}")

    lines = result.stdout.splitlines()
    sections = {"UPTIME": [], "DISK": [], "RELEASE": []}
    current = None
    for line in lines:
        m = re.match(r"---(\w+)---", line)
        if m:
            current = m.group(1)
            continue
        if current:
            sections[current].append(line)

    return HealthCheckResult(
        reachable=True,
        detail=f"{user}@{host} joignable",
        uptime=(sections["UPTIME"][0].strip() if sections["UPTIME"] else None),
        disk_free=(sections["DISK"][0].strip() if sections["DISK"] else None),
        os_release=(sections["RELEASE"][0].strip() if sections["RELEASE"] else None),
        raw_lines=lines,
    )
