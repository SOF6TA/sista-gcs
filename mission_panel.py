"""Panneau mission : table des points de passage (type Mission Planner /
OutdoorNav) + commandes Demarrer / Pause / Arreter + journal d'etat."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, QTableWidgetItem,
                                QPushButton, QLabel, QHeaderView, QListWidget, QListWidgetItem)

from app.data_model import AppModels


class MissionPanel(QWidget):
    waypoint_delete_requested = Signal(int)
    start_requested = Signal()
    pause_requested = Signal()
    stop_requested = Signal()

    def __init__(self, models: AppModels, parent=None):
        super().__init__(parent)
        self.models = models
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("<b>Mission</b>"))
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["#", "Position", "Tache", ""])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self.table)

        ctrl_row = QHBoxLayout()
        self.btn_start = QPushButton("Demarrer")
        self.btn_pause = QPushButton("Pause")
        self.btn_stop = QPushButton("Arreter")
        self.btn_start.setStyleSheet("background:#1f8a4c;color:white;font-weight:700;")
        self.btn_pause.setStyleSheet("background:#c99a12;color:#241c02;font-weight:700;")
        self.btn_stop.setStyleSheet("background:#c7433e;color:white;font-weight:700;")
        for b in (self.btn_start, self.btn_pause, self.btn_stop):
            ctrl_row.addWidget(b)
        layout.addLayout(ctrl_row)
        self.btn_start.clicked.connect(self.start_requested.emit)
        self.btn_pause.clicked.connect(self.pause_requested.emit)
        self.btn_stop.clicked.connect(self.stop_requested.emit)

        layout.addWidget(QLabel("<b>Journal</b>"))
        self.log_list = QListWidget()
        layout.addWidget(self.log_list, stretch=1)

        models.mission.waypoints_changed.connect(self._render_waypoints)
        models.mission.current_index_changed.connect(lambda _i: self._render_waypoints(models.mission.waypoints))
        models.mission.mission_state_changed.connect(self._on_state)
        models.log.entry_added.connect(self._on_log)

        self._on_state("idle")

    def _render_waypoints(self, wps):
        self.table.setRowCount(len(wps))
        current = self.models.mission.current_index
        for i, wp in enumerate(wps):
            self.table.setItem(i, 0, QTableWidgetItem(str(i + 1)))
            self.table.setItem(i, 1, QTableWidgetItem(f"{wp.x:.2f}, {wp.y:.2f}"))
            self.table.setItem(i, 2, QTableWidgetItem(wp.task))
            btn = QPushButton("✕")
            btn.setFixedWidth(28)
            btn.clicked.connect(lambda _c=False, idx=i: self.waypoint_delete_requested.emit(idx))
            self.table.setCellWidget(i, 3, btn)
            if i == current and self.models.mission.state == 'running':
                for col in range(3):
                    item = self.table.item(i, col)
                    if item:
                        item.setBackground(Qt.darkCyan)

    def _on_state(self, state: str):
        self.btn_start.setEnabled(state != 'running')
        self.btn_pause.setEnabled(state in ('running', 'paused'))
        self.btn_pause.setText("Reprendre" if state == 'paused' else "Pause")
        self.btn_stop.setEnabled(state != 'idle')

    def _on_log(self, timestamp: str, message: str, level: str):
        item = QListWidgetItem(f"{timestamp}  {message}")
        if level == 'crit':
            item.setForeground(Qt.red)
        elif level == 'warn':
            item.setForeground(Qt.darkYellow)
        self.log_list.insertItem(0, item)
        while self.log_list.count() > 200:
            self.log_list.takeItem(self.log_list.count() - 1)
