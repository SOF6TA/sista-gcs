"""
Client du protocole serie STK500v1 (bootloader Arduino Uno/Nano/Mega
classique, celui utilise par avrdude avec le programmateur "arduino").

Sourcage honnete des constantes :
  - Les opcodes de COMMANDE suivants ont ete verifies le 2026-12-11 contre
    la note d'application officielle Atmel AVR061 (protocole STK500) :
    Cmnd_STK_GET_SYNC=0x30, Cmnd_STK_SET_DEVICE=0x42,
    Cmnd_STK_ENTER_PROGMODE=0x50, Cmnd_STK_LEAVE_PROGMODE=0x51,
    Cmnd_STK_LOAD_ADDRESS=0x55, Cmnd_STK_UNIVERSAL=0x56,
    Cmnd_STK_PROG_PAGE=0x64, Cmnd_STK_READ_PAGE=0x74,
    Cmnd_STK_READ_SIGN=0x75.
  - Le marqueur de fin de trame Sync_CRC_EOP (0x20) et les 4 codes de
    reponse Resp_STK_INSYNC/OK/FAILED/NOSYNC (0x14/0x10/0x11/0x15)
    N'ONT PAS pu etre re-verifies contre le fichier source officiel
    (command.h/stk500_private.h) dans cette session -- les pages trouvees
    les referencent par nom sans en donner la valeur numerique. Ce sont
    neanmoins les valeurs universellement citees dans la documentation
    communautaire avrdude/Arduino (issues historiquement de ce meme
    command.h). Elles sont utilisees ici SOUS RESERVE de cette limite,
    explicitement signalee plutot que presentee comme verifiee a l'identique
    des opcodes de commande ci-dessus.

Sans Arduino connecte a cette session, sync() echoue honnêtement par
timeout -- aucune reponse n'est simulee.
"""
from dataclasses import dataclass
from typing import Optional

import serial

# -- opcodes de commande verifies (AVR061) -------------------------------- #
STK_GET_SYNC = 0x30
STK_SET_DEVICE = 0x42
STK_ENTER_PROGMODE = 0x50
STK_LEAVE_PROGMODE = 0x51
STK_LOAD_ADDRESS = 0x55
STK_UNIVERSAL = 0x56
STK_PROG_PAGE = 0x64
STK_READ_PAGE = 0x74
STK_READ_SIGN = 0x75

# -- terminateur + codes de reponse : cf. reserve de sourcage ci-dessus --- #
SYNC_CRC_EOP = 0x20
RESP_STK_INSYNC = 0x14
RESP_STK_OK = 0x10
RESP_STK_FAILED = 0x11
RESP_STK_NOSYNC = 0x15

PAGE_SIZE_DEFAULT = 128  # taille de page flash typique ATmega328P


@dataclass
class Stk500SyncResult:
    success: bool
    detail: str


class Stk500Client:
    def __init__(self, port: str, baud: int = 115200, timeout_s: float = 1.0):
        self.port = port
        self.baud = baud
        self.timeout_s = timeout_s
        self._ser: Optional[serial.Serial] = None

    def __enter__(self):
        # DTR toggle : reinitialise la plupart des cartes Arduino pour
        # entrer dans le bootloader, comme le fait avrdude reellement
        self._ser = serial.Serial(self.port, self.baud, timeout=self.timeout_s)
        self._ser.dtr = False
        self._ser.rts = False
        import time
        time.sleep(0.1)
        self._ser.dtr = True
        self._ser.rts = True
        time.sleep(0.3)
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._ser:
            self._ser.close()

    def _cmd(self, *opcode_bytes: int) -> bytes:
        self._ser.write(bytes(opcode_bytes) + bytes([SYNC_CRC_EOP]))
        return self._ser.read(2)

    def sync(self) -> Stk500SyncResult:
        try:
            resp = self._cmd(STK_GET_SYNC)
            if resp == bytes([RESP_STK_INSYNC, RESP_STK_OK]):
                return Stk500SyncResult(True, "bootloader STK500 detecte (INSYNC+OK recu)")
            return Stk500SyncResult(False, "aucune reponse de bootloader (timeout ou octets inattendus) "
                                            "-- verifier que la carte vient d'etre reinitialisee")
        except serial.SerialException as e:
            return Stk500SyncResult(False, f"erreur de port serie : {e}")

    def read_signature(self) -> Optional[bytes]:
        try:
            self._ser.write(bytes([STK_READ_SIGN, SYNC_CRC_EOP]))
            resp = self._ser.read(5)  # INSYNC + 3 octets signature + OK
            if len(resp) == 5 and resp[0] == RESP_STK_INSYNC and resp[4] == RESP_STK_OK:
                return resp[1:4]
            return None
        except serial.SerialException:
            return None

    def enter_progmode(self) -> bool:
        try:
            resp = self._cmd(STK_ENTER_PROGMODE)
            return resp == bytes([RESP_STK_INSYNC, RESP_STK_OK])
        except serial.SerialException:
            return False

    def leave_progmode(self) -> bool:
        try:
            resp = self._cmd(STK_LEAVE_PROGMODE)
            return resp == bytes([RESP_STK_INSYNC, RESP_STK_OK])
        except serial.SerialException:
            return False

    def load_address(self, word_address: int) -> bool:
        lo = word_address & 0xFF
        hi = (word_address >> 8) & 0xFF
        try:
            resp = self._cmd(STK_LOAD_ADDRESS, lo, hi)
            return resp == bytes([RESP_STK_INSYNC, RESP_STK_OK])
        except serial.SerialException:
            return False

    def prog_page(self, data: bytes, memtype: bytes = b"F") -> bool:
        """STK_PROG_PAGE : programme une page flash ('F') ou EEPROM ('E')."""
        size_hi = (len(data) >> 8) & 0xFF
        size_lo = len(data) & 0xFF
        try:
            self._ser.write(bytes([STK_PROG_PAGE, size_hi, size_lo]) + memtype + data +
                             bytes([SYNC_CRC_EOP]))
            resp = self._ser.read(2)
            return resp == bytes([RESP_STK_INSYNC, RESP_STK_OK])
        except serial.SerialException:
            return False

    def flash_image(self, start_address: int, image: bytes,
                     page_size: int = PAGE_SIZE_DEFAULT, progress_cb=None) -> Stk500SyncResult:
        """Sequence complete : sync -> enter_progmode -> (load_address +
        prog_page) par page -> leave_progmode. Chaque etape doit reellement
        reussir pour que la suivante soit tentee."""
        sync = self.sync()
        if not sync.success:
            return sync
        if not self.enter_progmode():
            return Stk500SyncResult(False, "ENTER_PROGMODE refuse par le bootloader")

        total = len(image)
        padded = image + bytes([0xFF] * ((-len(image)) % page_size))
        for offset in range(0, len(padded), page_size):
            page = padded[offset:offset + page_size]
            word_addr = (start_address + offset) // 2
            if not self.load_address(word_addr):
                return Stk500SyncResult(False, f"LOAD_ADDRESS refuse a l'offset {offset}")
            if not self.prog_page(page):
                return Stk500SyncResult(False, f"PROG_PAGE refuse a l'offset {offset}")
            if progress_cb:
                progress_cb(min(offset + page_size, total), total)

        self.leave_progmode()
        return Stk500SyncResult(True, f"flashage termine ({total} octets ecrits sur {len(padded)} "
                                       f"avec bourrage 0xFF)")
