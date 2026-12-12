"""
Vue carte indoor : rendu reel d'un nav_msgs/OccupancyGrid (SLAM Toolbox),
avec edition de mission par clic (ajouter point de passage / POI / supprimer)
et affichage de la position/cap du robot et de la trace parcourue.
"""
from typing import Optional, List

from PySide6.QtCore import Qt, Signal, QPointF, QRectF
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QPolygonF, QImage, QPixmap
from PySide6.QtWidgets import QWidget, QToolButton, QHBoxLayout, QVBoxLayout, QFrame, QButtonGroup

from app.data_model import AppModels, Waypoint, OccupancyGridData

EDIT_NONE, EDIT_WAYPOINT, EDIT_POI, EDIT_DELETE = "none", "waypoint", "poi", "delete"


class MapWidget(QWidget):
    waypoint_added = Signal(object)     # Waypoint
    waypoint_deleted = Signal(int)      # index
    export_requested = Signal()         # demande d'export de la carte (PNG, horodate)

    def __init__(self, models: AppModels, parent=None):
        super().__init__(parent)
        self.models = models
        self.grid: Optional[OccupancyGridData] = None
        self.waypoints: List[Waypoint] = []
        self.robot_x = 0.0
        self.robot_y = 0.0
        self.robot_heading = 0.0
        self.path_trace: list[QPointF] = []
        self.edit_mode = EDIT_NONE
        self.zoom_px_per_m = 40.0
        self.pan = QPointF(40, 40)

        self.setMinimumSize(320, 240)
        self.setMouseTracking(True)

        models.occupancy_map.grid_changed.connect(self._on_grid)
        models.mission.waypoints_changed.connect(self._on_waypoints)
        models.telemetry.position_changed.connect(self._on_position)
        models.telemetry.heading_changed.connect(self._on_heading)
        models.telemetry.mission_mode_changed.connect(lambda *_: self.update())

        self._build_toolbar()

    # ------------------------------------------------------------------ #
    def _build_toolbar(self):
        self.toolbar = QFrame(self)
        self.toolbar.setStyleSheet(
            "QFrame{background:rgba(20,26,34,0.0);} "
            "QToolButton{background:palette(base);border:1px solid palette(mid);border-radius:6px;"
            "padding:4px;min-width:26px;min-height:26px;} "
            "QToolButton:checked{background:#ed7d31;color:#1a1200;}")
        lay = QVBoxLayout(self.toolbar)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)

        def mkbtn(text, tip, checkable=False):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.setCheckable(checkable)
            lay.addWidget(b)
            return b

        self.btn_zoom_in = mkbtn("+", "Zoomer")
        self.btn_zoom_out = mkbtn("−", "Dezoomer")
        self.btn_zoom_fit = mkbtn("▢", "Cadrer tout")
        self.btn_center_robot = mkbtn("⌖", "Centrer sur le robot")
        self.btn_export_map = mkbtn("⎙", "Exporter la carte (PNG, horodate, journalise)")

        self.btn_zoom_in.clicked.connect(lambda: self._zoom(1.25))
        self.btn_zoom_out.clicked.connect(lambda: self._zoom(0.8))
        self.btn_zoom_fit.clicked.connect(self._zoom_fit)
        self.btn_center_robot.clicked.connect(self._center_on_robot)
        self.btn_export_map.clicked.connect(self.export_requested.emit)

        self.edit_group = QButtonGroup(self)
        self.edit_group.setExclusive(True)
        self.btn_edit_wp = mkbtn("⚐", "Mode edition : point de passage", True)
        self.btn_edit_poi = mkbtn("◉", "Mode edition : point d'interet", True)
        self.btn_edit_del = mkbtn("✖", "Mode edition : supprimer", True)
        for b, mode in ((self.btn_edit_wp, EDIT_WAYPOINT), (self.btn_edit_poi, EDIT_POI), (self.btn_edit_del, EDIT_DELETE)):
            self.edit_group.addButton(b)
            b.clicked.connect(lambda _c=False, m=mode, bb=b: self._set_edit_mode(m if bb.isChecked() else EDIT_NONE))

        self.toolbar.move(8, 8)
        self.toolbar.adjustSize()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.toolbar.move(8, 8)

    def _set_edit_mode(self, mode: str):
        self.edit_mode = mode

    def _zoom(self, factor: float):
        self.zoom_px_per_m = max(5.0, min(400.0, self.zoom_px_per_m * factor))
        self.update()

    def _zoom_fit(self):
        if self.grid:
            w_m = self.grid.width * self.grid.resolution
            h_m = self.grid.height * self.grid.resolution
            if w_m > 0 and h_m > 0:
                self.zoom_px_per_m = min(self.width() / w_m, self.height() / h_m) * 0.9
        self.pan = QPointF(20, 20)
        self.update()

    def _center_on_robot(self):
        self.pan = QPointF(self.width() / 2 - self.robot_x * self.zoom_px_per_m,
                            self.height() / 2 - self.robot_y * self.zoom_px_per_m)
        self.update()

    # ------------------------------ donnees ----------------------------- #
    def _on_grid(self, grid: OccupancyGridData):
        self.grid = grid
        self.update()

    def _on_waypoints(self, wps):
        self.waypoints = list(wps)
        self.update()

    def _on_position(self, x, y):
        if self.models.telemetry.mission_mode != 'indoor':
            return
        self.robot_x, self.robot_y = x, y
        self.path_trace.append(QPointF(x, y))
        if len(self.path_trace) > 2000:
            self.path_trace.pop(0)
        self.update()

    def _on_heading(self, deg):
        self.robot_heading = deg
        self.update()

    # ------------------------------ interaction -------------------------- #
    def _screen_to_world(self, pt) -> tuple[float, float]:
        return ((pt.x() - self.pan.x()) / self.zoom_px_per_m,
                (pt.y() - self.pan.y()) / self.zoom_px_per_m)

    def mousePressEvent(self, event):
        if self.models.telemetry.mission_mode != 'indoor':
            return
        wx, wy = self._screen_to_world(event.position())
        if self.edit_mode == EDIT_DELETE:
            for i, wp in enumerate(self.waypoints):
                if (wp.x - wx) ** 2 + (wp.y - wy) ** 2 < 0.15 ** 2:
                    self.waypoint_deleted.emit(i)
                    return
        elif self.edit_mode in (EDIT_WAYPOINT, EDIT_POI):
            task = "inspect" if self.edit_mode == EDIT_POI else "goto"
            self.waypoint_added.emit(Waypoint(x=wx, y=wy, task=task))

    # ------------------------------ rendu --------------------------------- #
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#1a2430"))

        if self.models.telemetry.mission_mode != 'indoor':
            p.setPen(QColor("#8ba0b3"))
            p.drawText(self.rect(), Qt.AlignCenter, "Vue carte GPS active dans l'onglet OutdoorNav")
            return

        if self.grid:
            self._draw_grid(p)
        self._draw_path(p)
        self._draw_waypoints(p)
        self._draw_robot(p)

    def _draw_grid(self, p: QPainter):
        g = self.grid
        img = QImage(g.width, g.height, QImage.Format_RGB32)
        for row in range(g.height):
            for col in range(g.width):
                v = g.data[row * g.width + col]  # 0 = inconnu(encode), 1..101
                if v == 0:
                    color = 0xFF1a2430
                elif v >= 101:
                    color = 0xFF3cada0  # occupe (mur) -> accent teal
                else:
                    color = 0xFF24303c  # libre
                img.setPixel(col, g.height - 1 - row, color)
        pix = QPixmap.fromImage(img)
        target = QRectF(self.pan.x(), self.pan.y(),
                         g.width * g.resolution * self.zoom_px_per_m,
                         g.height * g.resolution * self.zoom_px_per_m)
        p.drawPixmap(target, pix, QRectF(pix.rect()))

    def _world_pt(self, x, y) -> QPointF:
        return QPointF(self.pan.x() + x * self.zoom_px_per_m, self.pan.y() + y * self.zoom_px_per_m)

    def _draw_path(self, p: QPainter):
        if len(self.path_trace) < 2:
            return
        p.setPen(QPen(QColor("#ed7d31"), 2, Qt.DashLine))
        pts = [self._world_pt(pt.x(), pt.y()) for pt in self.path_trace]
        for a, b in zip(pts, pts[1:]):
            p.drawLine(a, b)

    def _draw_waypoints(self, p: QPainter):
        for i, wp in enumerate(self.waypoints):
            pt = self._world_pt(wp.x, wp.y)
            color = QColor("#ed7d31") if wp.task == "goto" else QColor("#c56a1d")
            p.setBrush(QBrush(color))
            p.setPen(QPen(QColor("#1a1200"), 1))
            p.drawEllipse(pt, 9, 9)
            p.setPen(QColor("#1a1200"))
            p.drawText(QRectF(pt.x() - 9, pt.y() - 9, 18, 18), Qt.AlignCenter, str(i + 1))

    def _draw_robot(self, p: QPainter):
        center = self._world_pt(self.robot_x, self.robot_y)
        p.save()
        p.translate(center)
        p.rotate(self.robot_heading)
        poly = QPolygonF([QPointF(0, -12), QPointF(9, 10), QPointF(0, 4), QPointF(-9, 10)])
        p.setBrush(QBrush(QColor("#2f7dd6")))
        p.setPen(QPen(QColor("#e8eef3"), 1))
        p.drawPolygon(poly)
        p.restore()
