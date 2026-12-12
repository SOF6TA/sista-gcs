"""Boite de dialogue Parametres : hote/port rosbridge et web_video_server."""
from PySide6.QtWidgets import (QDialog, QFormLayout, QLineEdit, QSpinBox, QDialogButtonBox,
                                QVBoxLayout, QLabel)

from app.config import ConnectionConfig


class SettingsDialog(QDialog):
    def __init__(self, cfg: ConnectionConfig, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Parametres de connexion")
        self.cfg = cfg

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "Adresse de la station sol / du robot exposant rosbridge_suite\n"
            "et web_video_server (voir le lancement de ugv_bringup)."))

        form = QFormLayout()
        self.host_edit = QLineEdit(cfg.rosbridge_host)
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(cfg.rosbridge_port)
        self.wvs_host_edit = QLineEdit(cfg.web_video_server_host)
        self.wvs_port_spin = QSpinBox()
        self.wvs_port_spin.setRange(1, 65535)
        self.wvs_port_spin.setValue(cfg.web_video_server_port)

        form.addRow("Hote rosbridge", self.host_edit)
        form.addRow("Port rosbridge", self.port_spin)
        form.addRow("Hote web_video_server", self.wvs_host_edit)
        form.addRow("Port web_video_server", self.wvs_port_spin)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def result_config(self) -> ConnectionConfig:
        self.cfg.rosbridge_host = self.host_edit.text().strip()
        self.cfg.rosbridge_port = self.port_spin.value()
        self.cfg.web_video_server_host = self.wvs_host_edit.text().strip()
        self.cfg.web_video_server_port = self.wvs_port_spin.value()
        return self.cfg
