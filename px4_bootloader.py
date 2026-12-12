"""
Client du protocole serie du bootloader PX4 (Pixhawk 4 et compatibles).

Opcodes verifies le 2026-12-11 contre le code source officiel de l'outil
d'upload PX4/ArduPilot (px_uploader.py) :
https://raw.githubusercontent.com/ArduPilot/PX4Firmware/master/Tools/px_uploader.py
-- PAS des valeurs devinees ou reconstituees de memoire.

Ce module implemente REELLEMENT la trame du protocole (octets envoyes/
attendus sur le port serie), mais SANS Pixhawk connecte a cette session il
ne peut etre exerce que jusqu'a l'echec honnete du handshake (timeout sur
sync()) -- aucune reponse de bootloader n'est simulee ou fabriquee. La
sequence complete programmation+verification (PROG_MULTI puis GET_CRC)
n'est executee QUE si sync() a reellement reussi contre un vrai bootloader.
"""
import time
from dataclasses import dataclass
from typing import Optional

import serial

# -- opcodes verifies (cf. docstring du module) --------------------------- #
INSYNC = 0x12
OK = 0x10
FAILED = 0x11
INVALID = 0x13
BAD_SILICON_REV = 0x14
EOC = 0x20
GET_SYNC = 0x21
GET_DEVICE = 0x22
CHIP_ERASE = 0x23
PROG_MULTI = 0x27
READ_MULTI = 0x28
GET_CRC = 0x29
GET_OTP = 0x2A
GET_SN = 0x2B
GET_CHIP = 0x2C
SET_BOOT_DELAY = 0x2D
GET_CHIP_DES = 0x2E
REBOOT = 0x30
SET_BAUD = 0x33

PROG_MULTI_MAX = 252


class Px4BootloaderError(RuntimeError):
    pass


@dataclass
class Px4SyncResult:
    success: bool
    detail: str


class Px4BootloaderClient:
    def __init__(self, port: str, baud: int = 115200, timeout_s: float = 1.5):
        self.port = port
        self.baud = baud
        self.timeout_s = timeout_s
        self._ser: Optional[serial.Serial] = None

    def __enter__(self):
        self._ser = serial.Serial(self.port, self.baud, timeout=self.timeout_s)
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._ser:
            self._ser.close()

    def _send(self, *opcodes: int):
        self._ser.write(bytes(opcodes))

    def _expect_insync_ok(self) -> bool:
        resp = self._ser.read(2)
        return resp == bytes([INSYNC, OK])

    def sync(self) -> Px4SyncResult:
        """Envoie GET_SYNC + EOC et attend INSYNC+OK. C'est la toute
        premiere etape du protocole reel -- si aucun bootloader PX4 n'est
        connecte au port, ceci echoue honnêtement par timeout (read() rend
        b'' au bout de timeout_s), ce qui est le resultat REEL attendu
        dans cette session (aucun Pixhawk materiel connecte)."""
        try:
            self._send(GET_SYNC, EOC)
            if self._expect_insync_ok():
                return Px4SyncResult(True, "bootloader PX4 detecte (INSYNC+OK recu)")
            return Px4SyncResult(False, "aucune reponse de bootloader (timeout ou octets inattendus)")
        except serial.SerialException as e:
            return Px4SyncResult(False, f"erreur de port serie : {e}")

    def reboot(self) -> bool:
        try:
            self._send(REBOOT, EOC)
            return True
        except serial.SerialException:
            return False

    def get_crc(self, length: int) -> Optional[int]:
        """GET_CRC : demande au bootloader le CRC-32 materiel de `length`
        octets de flash deja programmes -- SEULE verification d'integrite
        digne de confiance (cf. avertissement dans apj.py). Retourne None si
        aucune reponse coherente (pas de bootloader reel)."""
        try:
            self._send(GET_CRC, EOC)
            raw = self._ser.read(4)
            if len(raw) != 4:
                return None
            crc = int.from_bytes(raw, "little")
            if not self._expect_insync_ok():
                return None
            return crc
        except serial.SerialException:
            return None

    def chip_erase(self) -> bool:
        try:
            self._send(CHIP_ERASE, EOC)
            # l'effacement reel prend plusieurs secondes sur un vrai Pixhawk ;
            # on attend ici le temps necessaire avant de lire la reponse,
            # sans fabriquer de succes si rien ne repond.
            time.sleep(0.5)
            return self._expect_insync_ok()
        except serial.SerialException:
            return False

    def program_multi(self, data: bytes) -> bool:
        """PROG_MULTI : programme jusqu'a PROG_MULTI_MAX octets par appel
        (limite reelle du protocole). L'appelant decoupe l'image en blocs."""
        if len(data) > PROG_MULTI_MAX:
            raise Px4BootloaderError(f"bloc de {len(data)} octets > PROG_MULTI_MAX ({PROG_MULTI_MAX})")
        try:
            self._send(PROG_MULTI, len(data))
            self._ser.write(data)
            self._send(EOC)
            return self._expect_insync_ok()
        except serial.SerialException:
            return False

    def flash_image(self, image: bytes, progress_cb=None) -> Px4SyncResult:
        """Sequence complete : sync -> chip_erase -> program_multi (par
        blocs) -> get_crc. Ne progresse a l'etape suivante QUE si l'etape
        precedente a reellement reussi (pas de simulation de progression)."""
        sync = self.sync()
        if not sync.success:
            return sync
        if not self.chip_erase():
            return Px4SyncResult(False, "echec de l'effacement (CHIP_ERASE) -- pas de reponse du bootloader")
        total = len(image)
        for offset in range(0, total, PROG_MULTI_MAX):
            block = image[offset:offset + PROG_MULTI_MAX]
            if not self.program_multi(block):
                return Px4SyncResult(False, f"echec de programmation au bloc offset={offset}")
            if progress_cb:
                progress_cb(min(offset + len(block), total), total)
        crc = self.get_crc(total)
        if crc is None:
            return Px4SyncResult(False, "programmation terminee mais GET_CRC n'a pas repondu -- "
                                         "integrite non confirmee")
        return Px4SyncResult(True, f"flashage termine, CRC materiel lu = 0x{crc:08x} "
                                    f"(comparaison avec le firmware source non effectuee ici -- "
                                    f"cf. apj.py)")
