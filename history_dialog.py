"""
Fenetre "Journal & historique" : donne acces en lecture a tout ce que
DataLogger (app/data_logger.py) a ecrit dans la base SQLite locale --
journal des operations, missions executees (avec leur trajectoire reelle),
et cartes exportees. Repond a la demande : stocker et pouvoir consulter
la telemetrie, les trajectoires, les missions planifiees et les cartes
generees, pas seulement les ecrire sur disque sans jamais les revoir.
"""
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QTabWidget, QListWidget, QListWidgetItem,
                                QLabel, QWidget, QHBoxLayout, QPushButton, QFileDialog,
                                QSplitter, QTextEdit)
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap

from app.data_logger import DataLogger


class HistoryDialog(QDialog):
    def __init__(self, data_logger: DataLogger, parent=None):
        super().__init__(parent)
        self.data_logger = data_logger
        self.setWindowTitle("Journal & historique — SISTA GCS")
        self.resize(820, 560)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"<b>Base locale :</b> {data_logger.db_path}"))

        tabs = QTabWidget()
        layout.addWidget(tabs, stretch=1)

        tabs.addTab(self._build_log_tab(), "Journal des operations")
        tabs.addTab(self._build_missions_tab(), "Missions executees")
        tabs.addTab(self._build_maps_tab(), "Cartes exportees")

    # ------------------------------------------------------------------ #
    def _build_log_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        listw = QListWidget()
        for ts, level, message in self.data_logger.recent_log(500):
            item = QListWidgetItem(f"{ts}  [{level}]  {message}")
            if level == "crit":
                item.setForeground(Qt.red)
            elif level == "warn":
                item.setForeground(Qt.darkYellow)
            listw.addItem(item)
        lay.addWidget(listw)
        return w

    # ------------------------------------------------------------------ #
    def _build_missions_tab(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        splitter = QSplitter(Qt.Horizontal)
        lay.addWidget(splitter)

        self.missions_list = QListWidget()
        self.runs = self.data_logger.list_mission_runs(200)
        for run in self.runs:
            label = f"#{run.id}  {run.name}  [{run.mission_mode}]  {run.started_at} -> {run.ended_at or 'en cours'}"
            self.missions_list.addItem(label)
        splitter.addWidget(self.missions_list)

        self.mission_detail = QTextEdit()
        self.mission_detail.setReadOnly(True)
        splitter.addWidget(self.mission_detail)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)

        self.missions_list.currentRowChanged.connect(self._show_mission_detail)
        if self.runs:
            self.missions_list.setCurrentRow(0)
        return w

    def _show_mission_detail(self, row: int):
        if row < 0 or row >= len(self.runs):
            self.mission_detail.setPlainText("")
            return
        run = self.runs[row]
        points = self.data_logger.trajectory_for_run(run.id)
        text = [f"Mission : {run.name}", f"Mode : {run.mission_mode}",
                f"Demarree : {run.started_at}", f"Terminee : {run.ended_at or '(en cours)'}",
                f"Resultat : {run.outcome or '-'}", "",
                f"Trajectoire reelle enregistree : {len(points)} points"]
        for ts, x, y in points[:200]:
            text.append(f"  {ts}   x={x:.2f}  y={y:.2f}")
        if len(points) > 200:
            text.append(f"  ... ({len(points) - 200} points supplementaires non affiches)")
        self.mission_detail.setPlainText("\n".join(text))

    # ------------------------------------------------------------------ #
    def _build_maps_tab(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        self.maps_list = QListWidget()
        self.maps = self.data_logger.list_map_exports(200)
        for created_at, name, file_path, mode in self.maps:
            self.maps_list.addItem(f"{created_at}  [{mode}]  {name}")
        lay.addWidget(self.maps_list, stretch=1)

        preview_col = QVBoxLayout()
        self.map_preview = QLabel("Selectionnez une carte pour l'apercu")
        self.map_preview.setAlignment(Qt.AlignCenter)
        self.map_preview.setMinimumSize(360, 280)
        self.map_preview.setStyleSheet("background:#0e1620;border:1px solid #30465f;")
        preview_col.addWidget(self.map_preview, stretch=1)
        btn_open_folder = QPushButton("Ouvrir le dossier des cartes")
        btn_open_folder.clicked.connect(self._open_maps_folder)
        preview_col.addWidget(btn_open_folder)
        lay.addLayout(preview_col, stretch=1)

        self.maps_list.currentRowChanged.connect(self._show_map_preview)
        if self.maps:
            self.maps_list.setCurrentRow(0)
        return w

    def _show_map_preview(self, row: int):
        if row < 0 or row >= len(self.maps):
            return
        _created_at, _name, file_path, _mode = self.maps[row]
        pix = QPixmap(file_path)
        if pix.isNull():
            self.map_preview.setText(f"Fichier introuvable :\n{file_path}")
        else:
            self.map_preview.setPixmap(
                pix.scaled(self.map_preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _open_maps_folder(self):
        from app.data_logger import default_maps_dir
        QFileDialog.getOpenFileName(self, "Dossier des cartes", str(default_maps_dir()))
