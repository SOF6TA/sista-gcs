"""Barre superieure : menu, retour d'etat texte, bascule IndoorNav/OutdoorNav,
selecteur de source (simulateur / reel), indicateur d'etat avec historique."""
import os

from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QLabel, QPushButton, QMenu, QButtonGroup,
                                QToolButton)

from app.data_model import AppModels

ICON_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "resources", "icon.png")


class TopBar(QWidget):
    settings_requested = Signal()
    history_requested = Signal()
    mode_changed = Signal(str)          # "indoor" | "outdoor"
    # Le choix de source (simulateur/reel) et de liaison se fait maintenant
    # dans ConnectionBar (app/widgets/connection_bar.py), a la Mission
    # Planner -- remplace l'ancien menu "Source" simplifie de cette barre.

    def __init__(self, models: AppModels, parent=None):
        super().__init__(parent)
        self.models = models
        self.setStyleSheet("background:#132743;color:white;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)

        self.menu_btn = QToolButton()
        self.menu_btn.setText("☰")
        menu = QMenu(self.menu_btn)
        menu.addAction("Tableau de bord")
        action_settings = menu.addAction("Parametres...")
        menu.addAction("Etat systeme")
        menu.addAction("Planificateur de missions")
        action_history = menu.addAction("Journal && historique...")
        menu.addAction("Fichiers")
        menu.addSeparator()
        menu.addAction("Aide")
        action_settings.triggered.connect(self.settings_requested.emit)
        action_history.triggered.connect(self.history_requested.emit)
        self.menu_btn.setMenu(menu)
        self.menu_btn.setPopupMode(QToolButton.InstantPopup)
        lay.addWidget(self.menu_btn)

        logo_chip = QLabel()
        logo_chip.setStyleSheet("background:white;border-radius:6px;padding:3px;")
        if os.path.exists(ICON_PATH):
            pix = QPixmap(ICON_PATH).scaledToHeight(26, Qt.SmoothTransformation)
            logo_chip.setPixmap(pix)
        lay.addWidget(logo_chip)
        lay.addWidget(QLabel("<b>SISTA ROBOTIC.DZ</b>"))

        self.feedback_label = QLabel("Pret — aucune mission active")
        self.feedback_label.setStyleSheet("color:rgba(255,255,255,0.75);")
        lay.addWidget(self.feedback_label, stretch=1)

        self.btn_indoor = QPushButton("INDOOR")
        self.btn_outdoor = QPushButton("OUTDOOR")
        for b in (self.btn_indoor, self.btn_outdoor):
            b.setCheckable(True)
        self.btn_indoor.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.btn_indoor)
        group.addButton(self.btn_outdoor)
        self.btn_indoor.toggled.connect(lambda c: c and self.mode_changed.emit('indoor'))
        self.btn_outdoor.toggled.connect(lambda c: c and self.mode_changed.emit('outdoor'))
        lay.addWidget(self.btn_indoor)
        lay.addWidget(self.btn_outdoor)

        self.status_btn = QToolButton()
        self.status_btn.setText("● Operationnel")
        self.status_btn.setStyleSheet("color:#1f8a4c;font-weight:700;")
        self.status_menu = QMenu(self.status_btn)
        self.status_btn.setMenu(self.status_menu)
        self.status_btn.setPopupMode(QToolButton.InstantPopup)
        lay.addWidget(self.status_btn)

        models.telemetry.connection_state_changed.connect(self._on_connection_state)
        models.log.entry_added.connect(self._on_log)

    def set_feedback(self, text: str):
        self.feedback_label.setText(text)

    def _on_connection_state(self, state: str):
        colors = {"connected": "#1f8a4c", "connecting": "#c99a12", "disconnected": "#c7433e"}
        labels = {"connected": "Operationnel", "connecting": "Connexion...", "disconnected": "Deconnecte"}
        self.status_btn.setStyleSheet(f"color:{colors.get(state, '#c7433e')};font-weight:700;")
        self.status_btn.setText(f"● {labels.get(state, 'Deconnecte')}")

    def _on_log(self, timestamp, message, level):
        action = self.status_menu.addAction(f"{timestamp}  {message}")
        action.setEnabled(False)
        actions = self.status_menu.actions()
        if len(actions) > 15:
            self.status_menu.removeAction(actions[0])
