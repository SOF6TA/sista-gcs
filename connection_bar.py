"""Barre de connexion, dans l'esprit de Mission Planner : type de liaison,
port/hote, protocole, debit, et bouton Connecter/Deconnecter. Remplace
l'ancien menu "Source" simplifie de la TopBar -- voir app/link_config.py
pour la description complete de chaque type de liaison et ce qui est
reellement implemente vs. volontairement non-cable (RF RC, Ethernet/IP)."""
from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QLabel, QComboBox, QLineEdit,
                                QSpinBox, QPushButton, QStackedWidget, QToolButton,
                                QSizePolicy)

from app.link_config import (
    LinkType, LinkProtocol, LinkConfig, PROTOCOLS_FOR_LINK, DEFAULT_BAUD,
    BAUD_CHOICES, LINK_TYPE_LABELS, PROTOCOL_LABELS, IMPLEMENTED_PROTOCOLS,
    list_serial_ports, load_link_config, save_link_config,
)

# Ordre d'affichage dans le combo "Type de liaison" (reseau d'abord, puis
# liaisons serie, puis les deux non-implementees en dernier -- coherent avec
# Mission Planner qui liste TCP/UDP/COM en haut de son propre combo).
_LINK_TYPE_ORDER = [LinkType.TCP, LinkType.UDP, LinkType.USB, LinkType.LORA,
                     LinkType.XBEE, LinkType.RF_RC, LinkType.ETHERNET_IP]


class ConnectionBar(QWidget):
    connect_requested = Signal(object)   # LinkConfig
    disconnect_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(
            "background:#0e1f38;color:white;"
            "QComboBox,QLineEdit,QSpinBox{background:#1a2f52;color:white;border:1px solid #2c4a7a;"
            "border-radius:3px;padding:2px 6px;}")
        self._connected = False
        self.cfg = load_link_config()

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 10, 4)
        lay.setSpacing(8)

        lay.addWidget(QLabel("Liaison :"))

        self.type_combo = QComboBox()
        for lt in _LINK_TYPE_ORDER:
            self.type_combo.addItem(LINK_TYPE_LABELS[lt], lt.value)
        lay.addWidget(self.type_combo)

        # Zone port/hote : une pile de pages selon le type choisi (reseau vs
        # serie vs non-implemente), exactement comme Mission Planner change
        # le contenu a cote de son combo de type de connexion.
        self.port_stack = QStackedWidget()
        self.port_stack.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        # Page 0 : reseau (TCP/UDP)
        net_page = QWidget()
        net_lay = QHBoxLayout(net_page)
        net_lay.setContentsMargins(0, 0, 0, 0)
        self.host_edit = QLineEdit()
        self.host_edit.setPlaceholderText("Adresse IP (hote)")
        self.net_port_spin = QSpinBox()
        self.net_port_spin.setRange(1, 65535)
        net_lay.addWidget(QLabel("Hote"))
        net_lay.addWidget(self.host_edit, stretch=1)
        net_lay.addWidget(QLabel("Port"))
        net_lay.addWidget(self.net_port_spin)
        self.port_stack.addWidget(net_page)

        # Page 1 : serie (USB / LoRa / XBee)
        serial_page = QWidget()
        serial_lay = QHBoxLayout(serial_page)
        serial_lay.setContentsMargins(0, 0, 0, 0)
        self.serial_combo = QComboBox()
        self.serial_combo.setEditable(True)  # permet de saisir un port non enumere (ex. COM12 non detecte)
        self.refresh_btn = QToolButton()
        self.refresh_btn.setText("⟳")
        self.refresh_btn.setToolTip("Actualiser la liste des ports serie")
        self.refresh_btn.clicked.connect(self._refresh_serial_ports)
        self.baud_combo = QComboBox()
        for b in BAUD_CHOICES:
            self.baud_combo.addItem(str(b), b)
        serial_lay.addWidget(QLabel("Port"))
        serial_lay.addWidget(self.serial_combo, stretch=1)
        serial_lay.addWidget(self.refresh_btn)
        serial_lay.addWidget(QLabel("Debit"))
        serial_lay.addWidget(self.baud_combo)
        self.port_stack.addWidget(serial_page)

        # Page 2 : non implemente (RF RC / Ethernet-IP)
        stub_page = QWidget()
        stub_lay = QHBoxLayout(stub_page)
        stub_lay.setContentsMargins(0, 0, 0, 0)
        self.stub_label = QLabel()
        self.stub_label.setStyleSheet("color:#f0a34a;font-style:italic;")
        stub_lay.addWidget(self.stub_label, stretch=1)
        self.port_stack.addWidget(stub_page)

        lay.addWidget(self.port_stack, stretch=1)

        lay.addWidget(QLabel("Protocole :"))
        self.protocol_combo = QComboBox()
        lay.addWidget(self.protocol_combo)

        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("color:#c7433e;font-weight:700;")
        lay.addWidget(self.status_dot)

        self.connect_btn = QPushButton("Connecter")
        self.connect_btn.setStyleSheet(
            "QPushButton{background:#1f8a4c;color:white;font-weight:600;padding:4px 14px;border-radius:4px;}")
        self.connect_btn.clicked.connect(self._on_connect_clicked)
        lay.addWidget(self.connect_btn)

        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        self._refresh_serial_ports()
        self._load_from_cfg()
        self._on_type_changed()

    # ------------------------------------------------------------------ #
    def _refresh_serial_ports(self):
        current = self.serial_combo.currentText()
        self.serial_combo.clear()
        ports = list_serial_ports()
        self.serial_combo.addItems(ports)
        if current:
            idx = self.serial_combo.findText(current)
            if idx >= 0:
                self.serial_combo.setCurrentIndex(idx)
            else:
                self.serial_combo.setEditText(current)

    def _load_from_cfg(self):
        idx = self.type_combo.findData(self.cfg.link_type)
        if idx >= 0:
            self.type_combo.setCurrentIndex(idx)
        self.host_edit.setText(self.cfg.host)
        self.net_port_spin.setValue(self.cfg.net_port)
        if self.cfg.serial_port:
            self.serial_combo.setEditText(self.cfg.serial_port)
        baud_idx = self.baud_combo.findData(self.cfg.baudrate)
        if baud_idx >= 0:
            self.baud_combo.setCurrentIndex(baud_idx)

    def _current_link_type(self) -> LinkType:
        return LinkType(self.type_combo.currentData())

    def _on_type_changed(self, *_):
        lt = self._current_link_type()

        if lt in (LinkType.TCP, LinkType.UDP):
            self.port_stack.setCurrentIndex(0)
        elif lt in (LinkType.USB, LinkType.LORA, LinkType.XBEE):
            self.port_stack.setCurrentIndex(1)
            default_baud = DEFAULT_BAUD.get(lt)
            if default_baud is not None:
                bidx = self.baud_combo.findData(default_baud)
                if bidx >= 0:
                    self.baud_combo.setCurrentIndex(bidx)
        else:
            self.port_stack.setCurrentIndex(2)
            if lt == LinkType.RF_RC:
                self.stub_label.setText(
                    "Entree RC manette (USB HID) non implementee dans cette version -- "
                    "necessite une bibliotheque de lecture joystick/SDL, voir app/link_config.py")
            else:
                self.stub_label.setText(
                    "Protocole industriel EtherNet/IP (CIP) non implemente -- "
                    "sous-systeme distinct, futur travail AutoElec/SCADA")

        self.protocol_combo.clear()
        for proto in PROTOCOLS_FOR_LINK[lt]:
            self.protocol_combo.addItem(PROTOCOL_LABELS[proto], proto.value)

        implemented = lt not in (LinkType.RF_RC, LinkType.ETHERNET_IP)
        self.connect_btn.setEnabled(implemented or self._connected)

    def _on_connect_clicked(self):
        if self._connected:
            self.disconnect_requested.emit()
            return

        lt = self._current_link_type()
        protocol = LinkProtocol(self.protocol_combo.currentData())
        if protocol not in IMPLEMENTED_PROTOCOLS:
            return  # bouton deja desactive dans ce cas, garde-fou supplementaire

        cfg = LinkConfig(
            link_type=lt.value,
            protocol=protocol.value,
            host=self.host_edit.text().strip() or "127.0.0.1",
            net_port=self.net_port_spin.value(),
            serial_port=self.serial_combo.currentText().strip(),
            baudrate=self.baud_combo.currentData() or 115200,
        )
        self.cfg = cfg
        save_link_config(cfg)
        self.connect_requested.emit(cfg)

    # ------------------------------------------------------------------ #
    def set_connection_state(self, state: str):
        """A appeler depuis MainWindow sur telemetry.connection_state_changed."""
        self._connected = state == "connected"
        colors = {"connected": "#1f8a4c", "connecting": "#c99a12", "disconnected": "#c7433e"}
        self.status_dot.setStyleSheet(f"color:{colors.get(state, '#c7433e')};font-weight:700;")

        if state == "connected":
            self.connect_btn.setText("Deconnecter")
            self.connect_btn.setStyleSheet(
                "QPushButton{background:#c7433e;color:white;font-weight:600;padding:4px 14px;border-radius:4px;}")
            self.type_combo.setEnabled(False)
            self.port_stack.setEnabled(False)
            self.protocol_combo.setEnabled(False)
        else:
            self.connect_btn.setText("Connecter" if state != "connecting" else "Connexion...")
            self.connect_btn.setEnabled(state != "connecting")
            self.connect_btn.setStyleSheet(
                "QPushButton{background:#1f8a4c;color:white;font-weight:600;padding:4px 14px;border-radius:4px;}")
            self.type_combo.setEnabled(True)
            self.port_stack.setEnabled(True)
            self.protocol_combo.setEnabled(True)
