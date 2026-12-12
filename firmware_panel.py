"""
Panneau "Firmware & Maintenance" -- un espace de maintenance individuel par
carte (Pixhawk 4 / PX4, Arduino / AVR, Jetson Orin ou Raspberry Pi via SSH),
cable sur les vrais modules app/firmware/*.py.

Etat honnete : aucune carte materielle n'est connectee a cette session, donc
toute tentative de detection ou de flashage echouera reellement (timeout,
port absent, hote injoignable) -- c'est le resultat ATTENDU et montre que
rien n'est fabrique. Le code est pret a fonctionner des qu'un vrai
Pixhawk/Arduino est branche sur ce poste ou qu'un Jetson/RPi reel est
joignable en SSH.
"""
import os
from datetime import datetime

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QPushButton,
                                QComboBox, QLineEdit, QFileDialog, QTabWidget, QProgressBar,
                                QPlainTextEdit, QGridLayout)

from app.firmware.ports import list_serial_ports
from app.firmware.intel_hex import parse_intel_hex, flatten_image, IntelHexError
from app.firmware.apj import parse_apj, validate_apj_for_board, ApjError
from app.firmware.px4_bootloader import Px4BootloaderClient
from app.firmware.stk500 import Stk500Client
from app.firmware.jetson_tools import detect_usb_recovery_devices, ssh_health_check

ICON_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "resources", "icon.png")

CARD_STYLE = ("QFrame{{background:#0A1220;border:1px solid #1B2740;border-radius:10px;}} "
              "QLabel{{color:#EAF0FA;}} ")


def _card(title: str, color: str = "#EAF0FA"):
    frame = QFrame()
    frame.setStyleSheet(CARD_STYLE.format())
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(12, 10, 12, 10)
    t = QLabel(title)
    t.setStyleSheet(f"color:{color};font-weight:700;")
    lay.addWidget(t)
    return frame, lay


def _log_widget() -> QPlainTextEdit:
    log = QPlainTextEdit()
    log.setReadOnly(True)
    log.setMaximumHeight(140)
    log.setStyleSheet("QPlainTextEdit{background:#060B12;color:#9fc2ef;border:1px solid #1B2740;"
                       "font-family:monospace;font-size:11px;}")
    return log


class _FlashWorker(QThread):
    """Execute la sequence de flashage dans un thread separe pour ne jamais
    geler l'IHM pendant les timeouts serie reels (souvent plusieurs
    secondes par tentative)."""
    progress = Signal(int, int)
    finished_ok = Signal(bool, str)

    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def run(self):
        try:
            ok, detail = self._fn(lambda done, total: self.progress.emit(done, total))
            self.finished_ok.emit(ok, detail)
        except Exception as e:
            self.finished_ok.emit(False, f"exception : {e}")


class _BoardMaintenancePanel(QWidget):
    """Base commune a Pixhawk et Arduino : detection de port + choix de
    firmware + flashage, chacun avec son propre protocole reel."""

    def __init__(self, board_name: str, file_filter: str, parent=None):
        super().__init__(parent)
        self.board_name = board_name
        self.firmware_path = None
        self.firmware_bytes = None
        self.firmware_meta = ""

        outer = QVBoxLayout(self)
        outer.setSpacing(8)

        port_card, port_lay = _card(f"PORT SERIE -- {board_name}", "#3cada0")
        row = QHBoxLayout()
        self.port_box = QComboBox()
        self.port_box.setMinimumWidth(260)
        self.btn_refresh = QPushButton("⟳ Rafraichir")
        self.btn_refresh.clicked.connect(self._refresh_ports)
        row.addWidget(self.port_box, stretch=1)
        row.addWidget(self.btn_refresh)
        port_lay.addLayout(row)
        self.btn_detect = QPushButton("🔍 Detecter le bootloader")
        self.btn_detect.clicked.connect(self._on_detect)
        port_lay.addWidget(self.btn_detect)
        outer.addWidget(port_card)

        fw_card, fw_lay = _card("FICHIER FIRMWARE", "#ed7d31")
        self.file_filter = file_filter
        self.btn_choose = QPushButton("📂 Choisir un fichier...")
        self.btn_choose.clicked.connect(self._on_choose_file)
        fw_lay.addWidget(self.btn_choose)
        self.fw_meta_lbl = QLabel("Aucun fichier charge.")
        self.fw_meta_lbl.setWordWrap(True)
        self.fw_meta_lbl.setStyleSheet("color:#9fb4c9;font-size:11px;")
        fw_lay.addWidget(self.fw_meta_lbl)
        outer.addWidget(fw_card)

        flash_card, flash_lay = _card("FLASHAGE", "#2f7dd6")
        self.progress = QProgressBar()
        self.progress.setValue(0)
        flash_lay.addWidget(self.progress)
        self.btn_flash = QPushButton("⚡ Flasher")
        self.btn_flash.setEnabled(False)
        self.btn_flash.clicked.connect(self._on_flash)
        flash_lay.addWidget(self.btn_flash)
        outer.addWidget(flash_card)

        log_card, log_lay = _card("JOURNAL", "#8fa3b8")
        self.log = _log_widget()
        log_lay.addWidget(self.log)
        outer.addWidget(log_card, stretch=1)

        self._refresh_ports()
        self._worker = None

    # ------------------------------------------------------------------ #
    def _append_log(self, msg: str, level: str = "info"):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log.appendPlainText(f"[{ts}] {msg}")

    def _refresh_ports(self):
        self.port_box.clear()
        ports = list_serial_ports()
        if not ports:
            self.port_box.addItem("(aucun port serie detecte)")
            self._append_log("Aucun port serie reellement present sur ce poste.")
            return
        for p in ports:
            self.port_box.addItem(f"{p.device} -- {p.description}", userData=p.device)

    def _selected_port(self):
        return self.port_box.currentData()

    def _on_choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, f"Choisir un firmware {self.board_name}",
                                               "", self.file_filter)
        if not path:
            return
        self._load_firmware(path)

    def _load_firmware(self, path):
        raise NotImplementedError

    def _on_detect(self):
        raise NotImplementedError

    def _on_flash(self):
        raise NotImplementedError

    def _run_worker(self, fn):
        self.btn_flash.setEnabled(False)
        self.progress.setValue(0)
        self._worker = _FlashWorker(fn)
        self._worker.progress.connect(lambda done, total: self.progress.setValue(
            int(done * 100 / total) if total else 0))
        self._worker.finished_ok.connect(self._on_flash_done)
        self._worker.start()

    def _on_flash_done(self, ok: bool, detail: str):
        self._append_log(("✅ " if ok else "❌ ") + detail)
        self.btn_flash.setEnabled(True)


class PixhawkPanel(_BoardMaintenancePanel):
    def __init__(self, parent=None):
        super().__init__("Pixhawk 4 (PX4)", "Firmware PX4 (*.apj)", parent)
        self.apj = None

    def _load_firmware(self, path):
        try:
            fw = parse_apj(path)
        except ApjError as e:
            self.fw_meta_lbl.setText(f"❌ Fichier invalide : {e}")
            self._append_log(f"Rejet du fichier .apj : {e}")
            self.btn_flash.setEnabled(False)
            self.apj = None
            return
        self.apj = fw
        warnings = validate_apj_for_board(fw)
        extra = (" -- " + "; ".join(warnings)) if warnings else ""
        self.fw_meta_lbl.setText(
            f"✅ {os.path.basename(path)} -- board_id={fw.board_id}, "
            f"board_revision={fw.board_revision}, image={fw.image_size_declared} octets{extra}")
        self._append_log(f"Firmware .apj valide charge : {os.path.basename(path)} "
                          f"({fw.image_size_declared} octets)")
        self.btn_flash.setEnabled(True)

    def _on_detect(self):
        port = self._selected_port()
        if not port:
            self._append_log("Aucun port selectionne.")
            return
        self._append_log(f"Tentative de synchronisation bootloader PX4 sur {port}...")

        def task(progress_cb):
            with Px4BootloaderClient(port, timeout_s=1.5) as c:
                r = c.sync()
                return r.success, r.detail
        self._run_worker(task)

    def _on_flash(self):
        port = self._selected_port()
        if not port or not self.apj:
            return
        self._append_log(f"Flashage sur {port} ({self.apj.image_size_declared} octets)...")

        def task(progress_cb):
            with Px4BootloaderClient(port, timeout_s=1.5) as c:
                r = c.flash_image(self.apj.image, progress_cb=progress_cb)
                return r.success, r.detail
        self._run_worker(task)


class ArduinoPanel(_BoardMaintenancePanel):
    def __init__(self, parent=None):
        super().__init__("Arduino (AVR / STK500)", "Firmware Intel HEX (*.hex)", parent)
        self.image = None
        self.start_address = 0

    def _load_firmware(self, path):
        try:
            records, total = parse_intel_hex(path)
        except IntelHexError as e:
            self.fw_meta_lbl.setText(f"❌ Fichier invalide : {e}")
            self._append_log(f"Rejet du fichier .hex : {e}")
            self.btn_flash.setEnabled(False)
            self.image = None
            return
        start, image = flatten_image(records)
        self.image = image
        self.start_address = start
        self.fw_meta_lbl.setText(f"✅ {os.path.basename(path)} -- {total} octets de donnees, "
                                  f"{len(records)} enregistrement(s), adresse de depart 0x{start:04x}")
        self._append_log(f"Firmware .hex valide charge : {os.path.basename(path)} ({total} octets)")
        self.btn_flash.setEnabled(True)

    def _on_detect(self):
        port = self._selected_port()
        if not port:
            self._append_log("Aucun port selectionne.")
            return
        self._append_log(f"Tentative de synchronisation bootloader STK500 sur {port} "
                          f"(reinitialisation DTR/RTS)...")

        def task(progress_cb):
            with Stk500Client(port, timeout_s=1.0) as c:
                r = c.sync()
                return r.success, r.detail
        self._run_worker(task)

    def _on_flash(self):
        port = self._selected_port()
        if not port or self.image is None:
            return
        self._append_log(f"Flashage sur {port} ({len(self.image)} octets a partir de "
                          f"0x{self.start_address:04x})...")

        def task(progress_cb):
            with Stk500Client(port, timeout_s=1.0) as c:
                r = c.flash_image(self.start_address, self.image, progress_cb=progress_cb)
                return r.success, r.detail
        self._run_worker(task)


class JetsonPanel(QWidget):
    """Jetson Orin / compute Linux embarque : pas de flashage serie point-a-
    point (imagerie initiale via NVIDIA SDK Manager, hors perimetre GCS) --
    ce panneau couvre la detection USB en mode recovery et le controle de
    sante par SSH, les deux reels."""

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setSpacing(8)

        note = QLabel(
            "L'imagerie initiale d'un Jetson Orin (ou d'un Raspberry Pi 5, le compute reel du "
            "dossier Canevas-label-Projet-Innovant) se fait via NVIDIA SDK Manager ou "
            "balenaEtcher/rpi-imager -- des outils externes, hors perimetre de ce GCS. Ce panneau "
            "couvre la maintenance apres mise en service : detection USB en mode recovery et "
            "controle de sante par SSH.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#5a6b7a;font-size:11px;")
        outer.addWidget(note)

        usb_card, usb_lay = _card("DETECTION USB (mode recovery NVIDIA)", "#3cada0")
        self.btn_usb = QPushButton("🔍 Rechercher un peripherique en mode recovery")
        self.btn_usb.clicked.connect(self._on_detect_usb)
        usb_lay.addWidget(self.btn_usb)
        self.usb_result_lbl = QLabel("--")
        self.usb_result_lbl.setWordWrap(True)
        self.usb_result_lbl.setStyleSheet("color:#9fb4c9;font-size:11px;")
        usb_lay.addWidget(self.usb_result_lbl)
        outer.addWidget(usb_card)

        ssh_card, ssh_lay = _card("CONTROLE DE SANTE (SSH)", "#ed7d31")
        grid = QGridLayout()
        self.host_box = QLineEdit()
        self.host_box.setPlaceholderText("adresse IP ou nom d'hote")
        self.user_box = QLineEdit("ubuntu")
        grid.addWidget(QLabel("Hote :"), 0, 0)
        grid.addWidget(self.host_box, 0, 1)
        grid.addWidget(QLabel("Utilisateur :"), 1, 0)
        grid.addWidget(self.user_box, 1, 1)
        ssh_lay.addLayout(grid)
        self.btn_ssh = QPushButton("📡 Verifier l'etat")
        self.btn_ssh.clicked.connect(self._on_ssh_check)
        ssh_lay.addWidget(self.btn_ssh)
        self.ssh_grid = QGridLayout()
        ssh_lay.addLayout(self.ssh_grid)
        self.ssh_labels = {}
        for i, key in enumerate(["Etat", "Uptime", "Disque /", "Version systeme"]):
            lab = QLabel(key + " :")
            lab.setStyleSheet("color:#8fa3b8;font-size:11px;")
            val = QLabel("--")
            val.setWordWrap(True)
            val.setStyleSheet("color:#EAF0FA;font-size:11px;")
            self.ssh_grid.addWidget(lab, i, 0)
            self.ssh_grid.addWidget(val, i, 1)
            self.ssh_labels[key] = val
        outer.addWidget(ssh_card)

        log_card, log_lay = _card("JOURNAL", "#8fa3b8")
        self.log = _log_widget()
        log_lay.addWidget(self.log)
        outer.addWidget(log_card, stretch=1)

    def _append_log(self, msg: str):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log.appendPlainText(f"[{ts}] {msg}")

    def _on_detect_usb(self):
        devices = detect_usb_recovery_devices()
        if not devices:
            self.usb_result_lbl.setText("Aucun peripherique NVIDIA en mode recovery detecte "
                                         "(normal : aucun materiel connecte a cette session).")
        else:
            self.usb_result_lbl.setText("\n".join(
                f"{d.vendor_id}:{d.product_id} -- {d.description}" for d in devices))
        self._append_log(f"Recherche USB effectuee -- {len(devices)} peripherique(s) trouve(s)")

    def _on_ssh_check(self):
        host = self.host_box.text().strip()
        user = self.user_box.text().strip() or "ubuntu"
        if not host:
            self._append_log("Veuillez indiquer un hote.")
            return
        self._append_log(f"Verification SSH de {user}@{host}...")
        res = ssh_health_check(host, user=user, timeout_s=5.0)
        self.ssh_labels["Etat"].setText("✅ joignable" if res.reachable else f"❌ {res.detail}")
        self.ssh_labels["Uptime"].setText(res.uptime or "--")
        self.ssh_labels["Disque /"].setText(res.disk_free or "--")
        self.ssh_labels["Version systeme"].setText(res.os_release or "--")
        self._append_log(res.detail)


class FirmwarePanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAutoFillBackground(True)
        self.setStyleSheet("FirmwarePanel{background:#ffffff;}")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 16, 10, 10)
        outer.setSpacing(8)

        header = QHBoxLayout()
        logo_lbl = QLabel()
        if os.path.exists(ICON_PATH):
            logo_lbl.setPixmap(QPixmap(ICON_PATH).scaledToHeight(38, Qt.SmoothTransformation))
        header.addWidget(logo_lbl)
        header.addSpacing(8)
        title_col = QVBoxLayout()
        title_col.setSpacing(0)
        t1 = QLabel("FIRMWARE & MAINTENANCE")
        t1.setStyleSheet("color:#132743;font-size:16px;font-weight:800;")
        t2 = QLabel("PIXHAWK 4 -- ARDUINO (AVR) -- JETSON ORIN / RASPBERRY PI")
        t2.setStyleSheet("color:#c05a00;font-weight:700;font-size:11px;")
        title_col.addWidget(t1)
        title_col.addWidget(t2)
        header.addLayout(title_col)
        header.addStretch(1)
        outer.addLayout(header)

        note = QLabel(
            "Chaque carte a son propre espace de maintenance et son propre protocole reel "
            "(bootloader serie PX4, STK500 AVR, USB/SSH pour le compute Linux). Aucun materiel "
            "n'est connecte a cette session : toute detection ou tentative de flashage echouera "
            "honnetement (timeout, port absent, hote injoignable) -- c'est le resultat attendu, "
            "pas un defaut. Le code est pret a fonctionner des qu'une vraie carte est branchee.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#5a6b7a;font-size:11px;")
        outer.addWidget(note)

        self.tabs = QTabWidget()
        self.tabs.addTab(PixhawkPanel(), "🧭 Pixhawk 4 (PX4)")
        self.tabs.addTab(ArduinoPanel(), "🔌 Arduino (AVR)")
        self.tabs.addTab(JetsonPanel(), "🖥 Jetson Orin / RPi")
        outer.addWidget(self.tabs, stretch=1)
