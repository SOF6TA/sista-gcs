"""
Journal des operations + stockage persistant (SQLite).

Jusqu'ici, le journal (StatusLogModel), la telemetrie, les missions et les
trajectoires ne vivaient qu'en RAM : tout disparaissait a la fermeture de
l'application. Ce module ecoute les memes signaux Qt que les widgets et
ecrit une copie durable dans une base SQLite locale, afin de repondre a la
demande explicite : "stocker tous les parametres et la telemetrie et les
cartes generees et les trajectoires et les missions planifiees".

Emplacement de la base : ~/.local/share/SISTA_ROBOTIC_DZ/SISTA_GCS/ sur
Ubuntu, %LOCALAPPDATA%/SISTA_ROBOTIC_DZ/SISTA_GCS/ sur Windows (via
QStandardPaths -- coherent avec QSettings deja utilise par app/config.py,
meme couple organisation/application).
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QStandardPaths, QTimer
from PySide6.QtGui import QPixmap

from app.data_model import AppModels

# Interval entre deux instantanes de telemetrie : evite de saturer la base
# a chaque emission de signal (plusieurs par seconde en simulateur/MAVLink).
TELEMETRY_SNAPSHOT_INTERVAL_MS = 2000

SCHEMA = """
CREATE TABLE IF NOT EXISTS operations_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS telemetry_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    mission_run_id INTEGER,
    x REAL, y REAL, heading REAL,
    battery_pct REAL, voltage REAL,
    gps_fix TEXT, link_name TEXT, link_bars INTEGER,
    mission_mode TEXT, mavros_mode TEXT, armed INTEGER,
    connection_state TEXT
);
CREATE TABLE IF NOT EXISTS missions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    name TEXT NOT NULL,
    mission_mode TEXT,
    waypoints_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mission_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id INTEGER NOT NULL REFERENCES missions(id),
    started_at TEXT NOT NULL,
    ended_at TEXT,
    outcome TEXT
);
CREATE TABLE IF NOT EXISTS trajectory_points (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_run_id INTEGER NOT NULL REFERENCES mission_runs(id),
    ts TEXT NOT NULL,
    x REAL NOT NULL, y REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS map_exports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    name TEXT NOT NULL,
    file_path TEXT NOT NULL,
    mission_mode TEXT
);
"""


def default_db_path() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)
    if not base:
        base = str(Path.home() / ".sista_gcs")
    d = Path(base)
    d.mkdir(parents=True, exist_ok=True)
    return d / "sista_gcs.db"


def default_maps_dir() -> Path:
    d = default_db_path().parent / "cartes"
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class MissionRunRecord:
    id: int
    mission_id: int
    name: str
    mission_mode: str
    started_at: str
    ended_at: Optional[str]
    outcome: Optional[str]


class DataLogger(QObject):
    """Ecrit en continu dans une base SQLite locale. Ne remplace aucun
    signal existant : il les observe en parallele des widgets."""

    def __init__(self, models: AppModels, db_path: Optional[Path] = None, parent=None):
        super().__init__(parent)
        self.models = models
        self.db_path = db_path or default_db_path()
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.executescript(SCHEMA)
        self._conn.commit()

        self._active_mission_run_id: Optional[int] = None
        self._last_telemetry_ts = 0.0

        self._snapshot_timer = QTimer(self)
        self._snapshot_timer.setInterval(TELEMETRY_SNAPSHOT_INTERVAL_MS)
        self._snapshot_timer.timeout.connect(self._snapshot_telemetry)
        self._snapshot_timer.start()

        self._wire()

    # ------------------------------------------------------------------ #
    def _wire(self):
        self.models.log.entry_added.connect(self._on_log)
        self.models.mission.mission_state_changed.connect(self._on_mission_state)
        # NB : MissionModel.path_trace_point existe dans data_model.py mais
        # n'est jamais emis par le simulateur ni par ros_client/mavlink_client
        # (la trace affichee sur la carte est reconstruite localement par
        # MapWidget a partir de position_changed). On s'appuie donc ici sur
        # le signal reellement emis -- position_changed -- plutot que sur un
        # signal mort, et on ne garde que les points recus pendant une
        # mission active pour ne pas enregistrer les deplacements manuels.
        self.models.telemetry.position_changed.connect(self._on_position)

    def _now(self) -> str:
        return datetime.now().isoformat(timespec="seconds")

    # -- journal des operations ----------------------------------------- #
    def _on_log(self, timestamp: str, message: str, level: str):
        if self._conn is None:
            return
        self._conn.execute(
            "INSERT INTO operations_log (ts, level, message) VALUES (?, ?, ?)",
            (self._now(), level, message),
        )
        self._conn.commit()

    # -- telemetrie ------------------------------------------------------ #
    def _snapshot_telemetry(self):
        if self._conn is None:
            return
        t = self.models.telemetry
        self._conn.execute(
            "INSERT INTO telemetry_snapshots "
            "(ts, mission_run_id, x, y, heading, battery_pct, voltage, gps_fix, "
            " link_name, link_bars, mission_mode, mavros_mode, armed, connection_state) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (self._now(), self._active_mission_run_id, t.x, t.y, t.heading,
             t.battery_pct, t.voltage, t.gps_fix, t.link_name, t.link_bars,
             t.mission_mode, t.mavros_mode, int(t.armed), t.connection_state),
        )
        self._conn.commit()

    # -- missions et trajectoires ----------------------------------------- #
    def _on_mission_state(self, state: str):
        if state == "running" and self._active_mission_run_id is None:
            self._start_mission_run()
        elif state == "idle" and self._active_mission_run_id is not None:
            self._end_mission_run(outcome="terminee")

    def _start_mission_run(self):
        wps = self.models.mission.waypoints
        waypoints_json = json.dumps(
            [{"x": wp.x, "y": wp.y, "task": wp.task} for wp in wps]
        )
        name = f"Mission {self._now()}"
        cur = self._conn.execute(
            "INSERT INTO missions (created_at, name, mission_mode, waypoints_json) "
            "VALUES (?, ?, ?, ?)",
            (self._now(), name, self.models.telemetry.mission_mode, waypoints_json),
        )
        mission_id = cur.lastrowid
        cur = self._conn.execute(
            "INSERT INTO mission_runs (mission_id, started_at) VALUES (?, ?)",
            (mission_id, self._now()),
        )
        self._active_mission_run_id = cur.lastrowid
        self._conn.commit()

    def _end_mission_run(self, outcome: str):
        self._conn.execute(
            "UPDATE mission_runs SET ended_at = ?, outcome = ? WHERE id = ?",
            (self._now(), outcome, self._active_mission_run_id),
        )
        self._conn.commit()
        self._active_mission_run_id = None

    def _on_position(self, x: float, y: float):
        if self._conn is None or self._active_mission_run_id is None:
            return
        self._conn.execute(
            "INSERT INTO trajectory_points (mission_run_id, ts, x, y) VALUES (?, ?, ?, ?)",
            (self._active_mission_run_id, self._now(), x, y),
        )
        self._conn.commit()

    # -- cartes generees --------------------------------------------------- #
    def export_map(self, pixmap: QPixmap, mission_mode: str) -> Path:
        """Sauvegarde un instantane PNG de la vue carte active et journalise
        l'export. Utilise par le bouton "Exporter la carte"."""
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        name = f"carte_{mission_mode}_{ts}.png"
        path = default_maps_dir() / name
        pixmap.save(str(path), "PNG")
        self._conn.execute(
            "INSERT INTO map_exports (created_at, name, file_path, mission_mode) "
            "VALUES (?, ?, ?, ?)",
            (self._now(), name, str(path), mission_mode),
        )
        self._conn.commit()
        return path

    # -- lecture (pour la fenetre Historique) ------------------------------ #
    def recent_log(self, limit: int = 300):
        cur = self._conn.execute(
            "SELECT ts, level, message FROM operations_log ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return cur.fetchall()

    def list_mission_runs(self, limit: int = 100):
        cur = self._conn.execute(
            "SELECT mr.id, mr.mission_id, m.name, m.mission_mode, mr.started_at, "
            " mr.ended_at, mr.outcome "
            "FROM mission_runs mr JOIN missions m ON m.id = mr.mission_id "
            "ORDER BY mr.id DESC LIMIT ?",
            (limit,),
        )
        return [MissionRunRecord(*row) for row in cur.fetchall()]

    def trajectory_for_run(self, mission_run_id: int):
        cur = self._conn.execute(
            "SELECT ts, x, y FROM trajectory_points WHERE mission_run_id = ? ORDER BY id",
            (mission_run_id,),
        )
        return cur.fetchall()

    def list_map_exports(self, limit: int = 100):
        cur = self._conn.execute(
            "SELECT created_at, name, file_path, mission_mode FROM map_exports "
            "ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return cur.fetchall()

    def close(self):
        if self._conn is None:
            return
        self._snapshot_timer.stop()
        self._conn.commit()
        self._conn.close()
        self._conn = None
