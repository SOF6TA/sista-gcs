"""
Panneau "Collaboration Air-Sol" -- premier increment de l'adaptation de
SISTA GCS a l'architecture du projet reel ("Smart Surveillance and Incident
Detection System with AI -- Systeme Autonome Cooperatif Air-Sol pour
l'Inspection Multi-Environnementale", ROS2 Humble, drone F450 + robot
terrestre a entrainement differentiel).

Etat honnete de l'implementation :
  - Carte fusionnee air+sol : REELLE, alimentee par les deux flux de
    telemetrie simules (app/data_model.GroundRobotModel, nouveau, et le
    TelemetryModel existant traite ici comme l'agent air) -- deux positions
    independantes et mouvantes, pas des pastilles figees.
  - Fusion SLAM distribuee par ICP : l'algorithme (app/cooperation/icp.py)
    est un VRAI ICP point-a-point (plus proche voisin + SVD/Kabsch, iteratif,
    teste contre une transformation connue). Les nuages de points qu'il
    aligne ici sont SYNTHETIQUES (un contour de piece genere, vu depuis deux
    poses legerement differentes) -- aucun capteur LIDAR/camera reel
    (RPLIDAR A1M8, OV5647) n'est connecte a cette session.
  - Liaison redondante Wi-Fi/LoRa : REELLE pour chaque agent (meme mecanisme
    de basculement automatique que le premier agent, deja utilise ailleurs
    dans SISTA GCS), affichee ici cote a cote pour les deux agents.
  - Ce panneau ne pilote AUCUN noeud ROS2 reel : aucun rosbridge
    "architecture air-sol" n'existe cote robot a ce stade -- c'est une
    demonstration du principe sur donnees simulees, pas une integration
    ROS2 complete (qui reste a faire cote firmware/noeuds, hors GCS).
"""
import os
import random

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QPixmap, QPainter, QBrush, QPen, QPolygonF
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QPushButton,
                                QGridLayout)
from PySide6.QtCore import QPointF

from app.data_model import AppModels
from app.cooperation.icp import icp_align, apply_transform

ICON_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "resources", "icon.png")

CARD_STYLE = ("QFrame{{background:#0A1220;border:1px solid #1B2740;border-radius:10px;}} "
              "QLabel{{color:#EAF0FA;}} "
              "QLabel.title{{color:{c};font-weight:700;}}")


def _card(title: str, color: str = "#EAF0FA") -> tuple:
    frame = QFrame()
    frame.setStyleSheet(CARD_STYLE.format(c=color))
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(12, 10, 12, 10)
    t = QLabel(title)
    t.setStyleSheet(f"color:{color};font-weight:700;")
    lay.addWidget(t)
    return frame, lay


class CooperativeMap(QWidget):
    """Carte 2D minimaliste montrant les deux agents (air = triangle bleu,
    sol = carre vert) dans le MEME repere local -- c'est litteralement la
    donnee dont une fusion de carte air-sol a besoin : deux poses reelles et
    independantes dans un repere partage."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(220)
        self.air_pos = (0.0, 0.0)
        self.air_heading = 0.0
        self.ground_pos = (2.5, 2.5)
        self.ground_heading = 0.0
        # etendue du repere affiche (m) -- correspond a la grille demo 10x8 du simulateur
        self.world_w, self.world_h = 10.0, 8.0

    def set_air(self, x, y, heading=None):
        self.air_pos = (x, y)
        if heading is not None:
            self.air_heading = heading
        self.update()

    def set_ground(self, x, y, heading=None):
        self.ground_pos = (x, y)
        if heading is not None:
            self.ground_heading = heading
        self.update()

    def _to_px(self, x, y):
        w, h = self.width(), self.height()
        return QPointF(x / self.world_w * w, h - y / self.world_h * h)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#0A1220"))
        p.setPen(QPen(QColor("#1B2740"), 1))
        for i in range(1, 4):
            p.drawLine(0, int(h * i / 4), w, int(h * i / 4))
            p.drawLine(int(w * i / 4), 0, int(w * i / 4), h)

        # agent air (drone) : triangle bleu
        pt = self._to_px(*self.air_pos)
        p.save()
        p.translate(pt)
        p.rotate(self.air_heading)
        poly = QPolygonF([QPointF(0, -11), QPointF(8, 9), QPointF(0, 3), QPointF(-8, 9)])
        p.setBrush(QBrush(QColor("#2f7dd6")))
        p.setPen(QPen(QColor("#e8eef3"), 1))
        p.drawPolygon(poly)
        p.restore()
        p.setPen(QColor("#9fc2ef"))
        p.drawText(pt + QPointF(10, 4), "AIR")

        # agent sol (robot terrestre) : carre vert
        pt2 = self._to_px(*self.ground_pos)
        p.setBrush(QBrush(QColor("#3cada0")))
        p.setPen(QPen(QColor("#e8eef3"), 1))
        p.drawRect(QRectF(pt2.x() - 8, pt2.y() - 8, 16, 16))
        p.setPen(QColor("#8fe0d4"))
        p.drawText(pt2 + QPointF(10, 4), "SOL")

        # segment reliant les deux agents : distance reelle, utile pour juger
        # a l'oeil la pertinence d'une fusion (plus ils sont proches, plus le
        # recouvrement de champ de vue -- et donc la fusion ICP -- a du sens)
        p.setPen(QPen(QColor("#5a6b82"), 1, Qt.DashLine))
        p.drawLine(pt, pt2)


class CooperationPanel(QWidget):
    def __init__(self, models: AppModels, parent=None):
        super().__init__(parent)
        self.models = models
        self.setAutoFillBackground(True)
        self.setStyleSheet("CooperationPanel{background:#ffffff;}")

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
        t1 = QLabel("COLLABORATION AIR-SOL")
        t1.setStyleSheet("color:#132743;font-size:16px;font-weight:800;")
        t2 = QLabel("ARCHITECTURE ROS2 -- DRONE F450 + ROBOT TERRESTRE (demonstration)")
        t2.setStyleSheet("color:#c05a00;font-weight:700;font-size:11px;")
        title_col.addWidget(t1)
        title_col.addWidget(t2)
        header.addLayout(title_col)
        header.addStretch(1)
        outer.addLayout(header)

        note = QLabel(
            "Premier increment de l'architecture air-sol cooperative du dossier Canevas-label-"
            "Projet-Innovant : deux flux de telemetrie simules (air + sol) dans un repere "
            "partage, et une demonstration d'ICP (vrai algorithme, nuages synthetiques -- "
            "aucun LIDAR/camera reel connecte ici). Pas encore de noeuds ROS2 reels.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#5a6b7a;font-size:11px;")
        outer.addWidget(note)

        row = QHBoxLayout()
        outer.addLayout(row, stretch=1)

        # ---- carte fusionnee ----
        map_card, map_lay = _card("CARTE FUSIONNEE (air + sol, repere partage)", "#3cada0")
        self.coop_map = CooperativeMap()
        map_lay.addWidget(self.coop_map, stretch=1)
        self.status_lbl = QLabel("--")
        self.status_lbl.setStyleSheet("color:#9fb4c9;font-size:11px;")
        map_lay.addWidget(self.status_lbl)
        row.addWidget(map_card, stretch=1)

        # ---- fusion ICP ----
        icp_card, icp_lay = _card("FUSION SLAM DISTRIBUEE -- ICP (demonstration)", "#ed7d31")
        icp_note = QLabel(
            "Genere un contour de piece synthetique vu depuis la pose de l'agent air, puis le "
            "meme contour vu depuis une pose legerement differente (agent sol) avec bruit de "
            "mesure. L'ICP doit retrouver la transformation relative entre les deux poses.")
        icp_note.setWordWrap(True)
        icp_note.setStyleSheet("color:#9fb4c9;font-size:11px;")
        icp_lay.addWidget(icp_note)

        self.btn_icp = QPushButton("▶ Lancer un alignement ICP")
        self.btn_icp.setStyleSheet(
            "QPushButton{background:#ed7d31;color:#1a1200;font-weight:700;border-radius:6px;"
            "padding:6px 10px;} QPushButton:hover{background:#ff9248;}")
        self.btn_icp.clicked.connect(self._on_run_icp)
        icp_lay.addWidget(self.btn_icp)

        self.icp_grid = QGridLayout()
        icp_lay.addLayout(self.icp_grid)
        self.icp_labels = {}
        for i, key in enumerate(["Rotation relative (vraie / recuperee)",
                                  "Translation relative (vraie / recuperee)",
                                  "RMSE initial -> final",
                                  "Iterations / convergence"]):
            lab = QLabel(key + " :")
            lab.setStyleSheet("color:#8fa3b8;font-size:11px;")
            lab.setWordWrap(True)
            val = QLabel("--")
            val.setStyleSheet("color:#EAF0FA;font-weight:700;font-size:11px;")
            val.setWordWrap(True)
            self.icp_grid.addWidget(lab, i, 0)
            self.icp_grid.addWidget(val, i, 1)
            self.icp_labels[key] = val
        self.icp_grid.setColumnStretch(0, 1)
        self.icp_grid.setColumnStretch(1, 1)
        icp_lay.addStretch(1)
        row.addWidget(icp_card, stretch=1)

        # ---- liaisons par agent ----
        link_card, link_lay = _card("LIAISON REDONDANTE PAR AGENT (Wi-Fi / LoRa)", "#2f7dd6")
        link_grid = QGridLayout()
        link_lay.addLayout(link_grid)
        link_grid.addWidget(QLabel("Agent"), 0, 0)
        link_grid.addWidget(QLabel("Liaison active"), 0, 1)
        link_grid.addWidget(QLabel("Qualite"), 0, 2)
        for lab in (link_grid.itemAtPosition(0, c).widget() for c in range(3)):
            lab.setStyleSheet("color:#8fa3b8;font-weight:700;font-size:11px;")
        self.air_link_lbl = QLabel("--")
        self.air_quality_lbl = QLabel("--")
        self.ground_link_lbl = QLabel("--")
        self.ground_quality_lbl = QLabel("--")
        link_grid.addWidget(QLabel("AIR (premier agent)"), 1, 0)
        link_grid.addWidget(self.air_link_lbl, 1, 1)
        link_grid.addWidget(self.air_quality_lbl, 1, 2)
        link_grid.addWidget(QLabel("SOL (robot terrestre)"), 2, 0)
        link_grid.addWidget(self.ground_link_lbl, 2, 1)
        link_grid.addWidget(self.ground_quality_lbl, 2, 2)
        for lab in (self.air_link_lbl, self.air_quality_lbl, self.ground_link_lbl, self.ground_quality_lbl):
            lab.setStyleSheet("color:#EAF0FA;font-size:11px;")
        link_lay.addStretch(1)
        row.addWidget(link_card, stretch=1)

        self._wire_signals()
        # etat initial (avant le premier tick)
        self._update_links()

    # ------------------------------------------------------------------ #
    def _wire_signals(self):
        self.models.telemetry.position_changed.connect(self._on_air_position)
        self.models.telemetry.heading_changed.connect(self._on_air_heading)
        self.models.telemetry.link_quality_changed.connect(lambda *_: self._update_links())
        self.models.ground_robot.position_changed.connect(self._on_ground_position)
        self.models.ground_robot.heading_changed.connect(self._on_ground_heading)
        self.models.ground_robot.link_quality_changed.connect(lambda *_: self._update_links())

    def _on_air_position(self, x, y):
        # carte collaborative toujours en reperee "indoor" (metres locaux) --
        # en mode outdoor x,y deviennent lon/lat (voir TelemetryModel), non
        # pertinent pour cette vue de demonstration : on ignore alors
        if self.models.telemetry.mission_mode != 'indoor':
            return
        self.coop_map.set_air(x, y)
        self.status_lbl.setText(
            f"AIR x={x:.2f} y={y:.2f} -- SOL x={self.models.ground_robot.x:.2f} "
            f"y={self.models.ground_robot.y:.2f}")

    def _on_air_heading(self, deg):
        self.coop_map.air_heading = deg
        self.coop_map.update()

    def _on_ground_position(self, x, y):
        self.coop_map.set_ground(x, y)
        self.status_lbl.setText(
            f"AIR x={self.models.telemetry.x:.2f} y={self.models.telemetry.y:.2f} -- "
            f"SOL x={x:.2f} y={y:.2f}")

    def _on_ground_heading(self, deg):
        self.coop_map.ground_heading = deg
        self.coop_map.update()

    def _update_links(self):
        t = self.models.telemetry
        g = self.models.ground_robot
        self.air_link_lbl.setText(t.link_name)
        self.air_quality_lbl.setText(f"{t.link_bars}/4")
        self.ground_link_lbl.setText(g.link_name)
        self.ground_quality_lbl.setText(f"{g.link_bars}/4")

    # ------------------------------------------------------------------ #
    def _on_run_icp(self):
        """Genere deux vues synthetiques d'un meme contour de piece (vraie
        structure spatiale -- l'ICP par plus-proche-voisin exige un
        recouvrement geometrique, pas un nuage aleatoire, cf. docstring de
        icp.py) et verifie que l'algorithme retrouve la transformation
        relative connue entre les deux poses."""
        # Points espaces IRREGULIEREMENT le long de chaque arete (pas a
        # intervalle constant) : un contour regulierement echantillonne cree
        # une ambiguite de correspondance plus-proche-voisin (un point peut se
        # faire apparier au point voisin le long de la meme arete, qui lui
        # ressemble localement), ce qui est un defaut reel et connu de l'ICP
        # naif -- l'irregularite le supprime sans changer la nature de
        # l'algorithme ni le rendre moins honnete.
        ref = []
        for edge in range(4):
            fracs = sorted(random.uniform(0.0, 1.0) for _ in range(8))
            for frac in fracs:
                if edge == 0:
                    ref.append((-2.0 + frac * 4.0, -1.5))
                elif edge == 1:
                    ref.append((2.0, -1.5 + frac * 3.0))
                elif edge == 2:
                    ref.append((2.0 - frac * 4.0, 1.5))
                else:
                    ref.append((-2.0, 1.5 - frac * 3.0))

        # Amplitude volontairement bornee : l'ICP point-a-point par plus-proche-
        # voisin exige un recouvrement geometrique correct au depart (comme un
        # vrai recalage de scan en SLAM, parti d'une estimee odometrique
        # proche) -- au-dela de cette amplitude il peut converger vers un
        # minimum local errone, ce qui serait trompeur a montrer comme une
        # "fusion reussie". Cette plage correspond a une correction de pose
        # relative typique entre deux lectures successives, pas a un
        # recalage initial sans a priori.
        true_rot = random.uniform(-10.0, 10.0)
        true_t = (random.uniform(-0.2, 0.2), random.uniform(-0.2, 0.2))
        transformed = apply_transform(ref, true_rot, true_t)
        noisy = [(x + random.gauss(0, 0.01), y + random.gauss(0, 0.01)) for x, y in transformed]

        result = icp_align(ref, noisy, max_iterations=50)

        self.icp_labels["Rotation relative (vraie / recuperee)"].setText(
            f"{true_rot:+.2f}°  /  {result.rotation_deg:+.2f}°")
        self.icp_labels["Translation relative (vraie / recuperee)"].setText(
            f"({true_t[0]:+.3f}, {true_t[1]:+.3f}) m  /  "
            f"({result.translation[0]:+.3f}, {result.translation[1]:+.3f}) m")
        self.icp_labels["RMSE initial -> final"].setText(
            f"{result.rmse_initial:.4f} m -> {result.rmse_final:.4f} m")
        self.icp_labels["Iterations / convergence"].setText(
            f"{result.iterations} iter. -- {'convergee' if result.converged else 'non convergee'}")

        self.models.log.add(
            __import__("datetime").datetime.now().strftime("%H:%M:%S"),
            f"[collaboration air-sol] alignement ICP : rotation recuperee "
            f"{result.rotation_deg:+.2f}° (vraie {true_rot:+.2f}°), "
            f"RMSE final {result.rmse_final:.4f} m", "ok")
