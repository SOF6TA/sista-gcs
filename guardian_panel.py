"""
Panneau Guardian Station -- cybersecurite centralisee de la flotte, fusionne
dans SISTA GCS a la demande explicite de l'utilisateur ("fusionner le
logiciel guardian station avec SISTA GCS avec toutes les fonctionnalites").

Port fidele du demonstrateur HTML fourni (logiciel_Verssion_lite_pour_demo
_Guardian_Station_Pro.html) vers PySide6 natif, pour qu'il vive DANS la
meme fenetre que le pilotage (pas un fichier HTML a part) et partage le
meme cycle de test/verification que le reste de l'application.

Etat de l'implementation (honnete, pas de fonctionnalite maquillee) :
  - Supervision : implementee et testee ici (cette version).
  - Labo RF, IA & validation, Site & flotte, Incidents, Economie DZ,
    Deploiement, Administration : prevus dans les increments suivants --
    volet "en construction" explicite pour chacun, PAS de contenu
    invente a leur place.
Comme dans l'original, tout le moteur RF est un demonstrateur a regles
(app/guardian/engine.py) : aucun HackRF ni SDR n'est pilote ici.
"""
import os
from typing import Optional

from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QFrame,
                                QPushButton, QToolButton, QListWidget, QListWidgetItem, QTabWidget,
                                QComboBox, QSlider, QCheckBox, QSpinBox, QDoubleSpinBox, QTableWidget,
                                QTableWidgetItem, QHeaderView, QFileDialog, QMessageBox)

from app.guardian.engine import (GuardianEngine, ATTACK_META, ROLES, PERMISSIONS, run_validation_batch,
                                  link_budget, BANDS, gen_spectrum, measure_latency_budget,
                                  compute_roi, compute_financial_projection, FINANCIAL_SCENARIOS)
from app.widgets.guardian_spectrum_chart import SpectrumChart, RiskGauge, FleetMap, HistoryBars

CARD_STYLE = ("QFrame{{background:#0A1220;border:1px solid #1B2740;border-radius:10px;}} "
              "QLabel{{color:#EAF0FA;}} "
              "QLabel.title{{color:{c};font-weight:700;}}")

ICON_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "resources", "icon.png")

TABLE_STYLE = ("QTableWidget{background:#0A1220;color:#EAF0FA;gridline-color:#1B2740;"
               "border:1px solid #1B2740;} "
               "QTableWidget::item{padding:4px;} "
               "QTableWidget::item:selected{background:#1B2740;color:#EAF0FA;} "
               "QHeaderView::section{background:#132743;color:#EAF0FA;padding:5px;"
               "border:none;font-weight:700;}")


def _card(title: str, color: str = "#EAF0FA") -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setStyleSheet(CARD_STYLE.format(c=color))
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(12, 10, 12, 10)
    t = QLabel(title)
    t.setProperty("class", "title")
    t.setStyleSheet(f"color:{color};font-weight:700;")
    lay.addWidget(t)
    return frame, lay


class GuardianStationPanel(QWidget):
    emergency_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.engine = GuardianEngine(self)
        self.role = "Administrateur"
        self.setAutoFillBackground(True)
        self.setStyleSheet("GuardianStationPanel{background:#ffffff;}")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 16, 10, 10)
        outer.setSpacing(8)

        title_col = QVBoxLayout()
        title_col.setSpacing(0)
        title_top = QLabel("GUARDIAN STATION")
        title_top.setStyleSheet("color:#132743;font-size:16px;font-weight:800;")
        title_bottom = QLabel("CYBERSECURITE CENTRALISEE DE LA FLOTTE")
        title_bottom.setStyleSheet("color:#c05a00;font-weight:700;font-size:11px;")
        title_col.addWidget(title_top)
        title_col.addWidget(title_bottom)

        header = QHBoxLayout()
        logo_lbl = QLabel()
        if os.path.exists(ICON_PATH):
            logo_lbl.setPixmap(QPixmap(ICON_PATH).scaledToHeight(38, Qt.SmoothTransformation))
        header.addWidget(logo_lbl)
        header.addSpacing(8)
        header.addLayout(title_col)
        header.addStretch(1)
        self.role_box = QComboBox()
        self.role_box.addItems(ROLES)
        self.role_box.setCurrentText("Administrateur")
        self.role_box.currentTextChanged.connect(self._on_role_changed)
        header.addWidget(QLabel("Role :"))
        header.addWidget(self.role_box)
        self.btn_controls = QToolButton()
        self.btn_controls.setText("⚙ Controles")
        self.btn_controls.setCheckable(True)
        self.btn_controls.toggled.connect(self._toggle_controls)
        header.addWidget(self.btn_controls)
        outer.addLayout(header)

        self.emergency_banner = QLabel("🛑 ARRET D'URGENCE EN COURS — atterrissage automatique de la flotte")
        self.emergency_banner.setStyleSheet("background:#3A1414;color:#FFC9C6;border:1px solid #F0453D;"
                                             "border-radius:8px;padding:8px;font-weight:700;")
        self.emergency_banner.hide()
        outer.addWidget(self.emergency_banner)

        self.control_panel = self._build_control_panel()
        self.control_panel.hide()
        outer.addWidget(self.control_panel)

        self.sub_tabs = QTabWidget()
        outer.addWidget(self.sub_tabs, stretch=1)
        self.sub_tabs.addTab(self._build_supervision_tab(), "◉ Supervision")
        self.sub_tabs.addTab(self._build_placeholder_tab("🛠 Deploiement"), "🛠 Deploiement")
        self.sub_tabs.addTab(self._build_labo_rf_tab(), "📡 Labo RF")
        self.sub_tabs.addTab(self._build_economie_dz_tab(), "💰 Economie DZ")
        self.sub_tabs.addTab(self._build_site_flotte_tab(), "🗺 Site & flotte")
        self.sub_tabs.addTab(self._build_incidents_tab(), "🚨 Incidents")
        self.sub_tabs.addTab(self._build_ia_validation_tab(), "🧠 IA & validation")
        self.sub_tabs.addTab(self._build_administration_tab(), "🔐 Administration")

        self.status_bar = QLabel()
        self.status_bar.setStyleSheet("color:#8291AC;padding:6px;")
        outer.addWidget(self.status_bar)

        self.engine.tick.connect(self._on_tick)
        self.engine.alert_added.connect(self._on_alert)
        self.engine.drones_changed.connect(lambda _d: None)
        self.engine.incident_changed.connect(lambda _i: self._refresh_incidents_table())
        self.engine.tick.connect(lambda data: self.site_fleet_map.set_data(
            self.engine.drones, data["alert_drone_idx"]))
        self.engine.drones_changed.connect(lambda drones: self.site_fleet_map.set_data(drones, -1))

        self._apply_role_gating()
        self._refresh_static_cards()

    # ------------------------------------------------------------------ #
    def _build_placeholder_tab(self, label: str) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        msg = QLabel(f"<b>{label}</b><br><br>Module en construction -- prevu dans un increment "
                      "suivant de la fusion Guardian Station. Rien n'est affiche ici tant qu'il "
                      "n'est pas reellement implemente.")
        msg.setStyleSheet("color:#8291AC;padding:30px;")
        msg.setWordWrap(True)
        lay.addWidget(msg)
        lay.addStretch(1)
        return w

    # ------------------------------------------------------------------ #
    PRICING_PACKS = [
        ("Essentiel", "15 000 DZD/mois", ["1 site", "Supervision + alertes", "Support email"]),
        ("Pro", "45 000 DZD/mois", ["Jusqu'a 5 sites", "Guardian Station complet", "Support prioritaire"]),
        ("Entreprise", "Sur devis", ["Sites illimites", "Integration sur mesure", "Astreinte 24/7"]),
    ]

    def _build_economie_dz_tab(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        note_top = QLabel("Module economique -- calculateur a hypotheses modifiables, PAS un plan "
                           "financier audite ni des chiffres contractuels reels. Le seul chiffre "
                           "repris du dossier projet est le cout materiel indicatif (<1000 EUR/agent, "
                           "Canevas-label-Projet-Innovant) ; tout le reste (revenus, couts d'exploitation, "
                           "taux de croissance) est une hypothese que vous pouvez changer ci-dessous.")
        note_top.setWordWrap(True)
        note_top.setStyleSheet("color:#8291AC;padding:4px 8px;")
        outer.addWidget(note_top)

        top_row = QHBoxLayout()

        roi_card, roi_lay = _card("CALCULATEUR ROI", "#34D399")
        grid = QGridLayout()
        self.eco_agents_box = QSpinBox()
        self.eco_agents_box.setRange(1, 200)
        self.eco_agents_box.setValue(5)
        self.eco_cost_box = QDoubleSpinBox()
        self.eco_cost_box.setRange(100, 10000)
        self.eco_cost_box.setValue(1000)
        self.eco_cost_box.setSuffix(" EUR")
        self.eco_revenue_box = QDoubleSpinBox()
        self.eco_revenue_box.setRange(0, 5000)
        self.eco_revenue_box.setValue(250)
        self.eco_revenue_box.setSuffix(" EUR/mois")
        self.eco_opex_box = QDoubleSpinBox()
        self.eco_opex_box.setRange(0, 5000)
        self.eco_opex_box.setValue(80)
        self.eco_opex_box.setSuffix(" EUR/mois")
        for label, widget in (("Nombre d'agents (drone+robot) :", self.eco_agents_box),
                               ("Cout materiel par agent :", self.eco_cost_box),
                               ("Revenu mensuel par agent :", self.eco_revenue_box),
                               ("Cout d'exploitation mensuel par agent :", self.eco_opex_box)):
            r = grid.rowCount()
            grid.addWidget(QLabel(label), r, 0)
            grid.addWidget(widget, r, 1)
        roi_lay.addLayout(grid)
        for widget in (self.eco_agents_box, self.eco_cost_box, self.eco_revenue_box, self.eco_opex_box):
            widget.valueChanged.connect(self._on_economie_changed)
        self.roi_result_lbl = QLabel()
        self.roi_result_lbl.setWordWrap(True)
        self.roi_result_lbl.setStyleSheet("font-weight:700;padding-top:6px;")
        roi_lay.addWidget(self.roi_result_lbl)
        top_row.addWidget(roi_card, stretch=1)

        pricing_card, pricing_lay = _card("GRILLE TARIFAIRE (indicative, non contractuelle)", "#F0B429")
        pricing_table = QTableWidget(len(self.PRICING_PACKS), 3)
        pricing_table.setStyleSheet(TABLE_STYLE)
        pricing_table.setHorizontalHeaderLabels(["Offre", "Prix", "Inclus"])
        pricing_table.verticalHeader().setVisible(False)
        pricing_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for row, (name, price, features) in enumerate(self.PRICING_PACKS):
            pricing_table.setItem(row, 0, QTableWidgetItem(name))
            pricing_table.setItem(row, 1, QTableWidgetItem(price))
            pricing_table.setItem(row, 2, QTableWidgetItem(" / ".join(features)))
        pricing_lay.addWidget(pricing_table, stretch=1)
        top_row.addWidget(pricing_card, stretch=1)
        outer.addLayout(top_row)

        proj_card, proj_lay = _card("PROJECTION FINANCIERE SUR 3 ANS (4 scenarios, calcul reel)", "#60A5FA")
        note2 = QLabel("Croissance annuelle composee appliquee au revenu mensuel par agent ; couts "
                        "d'exploitation supposes constants. Taux illustratifs : " +
                        ", ".join(f"{n} {g * 100:+.0f}%" for n, g in FINANCIAL_SCENARIOS) + ".")
        note2.setWordWrap(True)
        note2.setStyleSheet("color:#8291AC;")
        proj_lay.addWidget(note2)
        self.financial_table = QTableWidget(0, 5)
        self.financial_table.setStyleSheet(TABLE_STYLE)
        self.financial_table.setHorizontalHeaderLabels(
            ["Scenario", "Annee 1 (cumule)", "Annee 2 (cumule)", "Annee 3 (cumule)", "Rentable des l'annee"])
        self.financial_table.verticalHeader().setVisible(False)
        self.financial_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        proj_lay.addWidget(self.financial_table, stretch=1)
        outer.addWidget(proj_card, stretch=1)

        self._on_economie_changed()
        return w

    def _on_economie_changed(self, *_args):
        agents = self.eco_agents_box.value()
        cost = self.eco_cost_box.value()
        revenue = self.eco_revenue_box.value()
        opex = self.eco_opex_box.value()

        roi = compute_roi(agents, cost, revenue, opex)
        payback_txt = f"{roi.payback_months} mois" if roi.payback_months else "jamais rentable a ces hypotheses"
        self.roi_result_lbl.setText(
            f"Investissement total : {roi.total_investment_eur:,.0f} EUR<br>"
            f"Profit mensuel (flotte) : {roi.monthly_profit_total_eur:,.0f} EUR | "
            f"Profit annuel : {roi.annual_profit_total_eur:,.0f} EUR<br>"
            f"Retour sur investissement : {payback_txt}".replace(",", " "))

        proj = compute_financial_projection(agents, cost, revenue, opex)
        self.financial_table.setRowCount(len(proj["scenarios"]))
        for row, (name, data) in enumerate(proj["scenarios"].items()):
            years = data["years"]
            self.financial_table.setItem(row, 0, QTableWidgetItem(f"{name} ({data['growth_rate']*100:+.0f}%)"))
            for col, y in enumerate(years, start=1):
                item = QTableWidgetItem(f"{y['cumulative']:,.0f} EUR".replace(",", " "))
                item.setForeground(QColor("#22C55E" if y["cumulative"] >= 0 else "#F0453D"))
                self.financial_table.setItem(row, col, item)
            profitable_year = next((y["year"] for y in years if y["cumulative"] >= 0), None)
            self.financial_table.setItem(
                row, 4, QTableWidgetItem(f"Annee {profitable_year}" if profitable_year else "Non rentable sur 3 ans"))

    # ------------------------------------------------------------------ #
    def _build_labo_rf_tab(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)

        top_row = QHBoxLayout()

        gains, gains_lay = _card("SDR -- GAINS (2x HackRF One, simulation)", "#A78BFA")
        note = QLabel("Les gains ci-dessous pilotent reellement l'intensite des spectres "
                       "synthetiques generes plus bas -- aucun HackRF n'est connecte a cette "
                       "session, donc aucune valeur materielle reelle n'est lue.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#8291AC;")
        gains_lay.addWidget(note)
        self.lna_slider = QSlider(Qt.Horizontal)
        self.lna_slider.setRange(0, 40)
        self.lna_slider.setValue(16)
        self.lna_lbl = QLabel("Gain LNA : 16 dB (plage HackRF One : 0-40 dB)")
        self.lna_slider.valueChanged.connect(self._on_rf_gain_changed)
        gains_lay.addWidget(self.lna_lbl)
        gains_lay.addWidget(self.lna_slider)
        self.vga_slider = QSlider(Qt.Horizontal)
        self.vga_slider.setRange(0, 62)
        self.vga_slider.setValue(20)
        self.vga_lbl = QLabel("Gain VGA : 20 dB (plage HackRF One : 0-62 dB)")
        self.vga_slider.valueChanged.connect(self._on_rf_gain_changed)
        gains_lay.addWidget(self.vga_lbl)
        gains_lay.addWidget(self.vga_slider)

        self.rf_state_box = QComboBox()
        self.rf_state_box.addItems(["normal", "spoof", "jam"])
        self.rf_state_box.currentIndexChanged.connect(self._on_rf_gain_changed)
        row = QHBoxLayout()
        row.addWidget(QLabel("Motif affiche :"))
        row.addWidget(self.rf_state_box)
        self.fhss_check = QCheckBox("FHSS -- sauts de frequence anti-brouillage (simulation)")
        self.fhss_check.toggled.connect(self._on_fhss_toggled)
        row.addWidget(self.fhss_check)
        gains_lay.addLayout(row)
        top_row.addWidget(gains, stretch=1)

        latency, latency_lay = _card("BUDGET DE LATENCE (7 etapes, mesure reelle)", "#F0B429")
        note2 = QLabel("Mesure reellement (time.perf_counter, moyenne sur plusieurs essais) le "
                        "temps logiciel de chaque etape SUR CETTE MACHINE -- ce n'est pas la "
                        "latence materielle d'un vrai HackRF/USB, et ce n'est pas la valeur "
                        "<120 ms rapportee sur le banc reel du dossier projet.")
        note2.setWordWrap(True)
        note2.setStyleSheet("color:#8291AC;")
        latency_lay.addWidget(note2)
        btn_measure = QPushButton("⏱ Mesurer le budget de latence")
        btn_measure.clicked.connect(self._on_measure_latency)
        latency_lay.addWidget(btn_measure)
        self.latency_table = QTableWidget(0, 2)
        self.latency_table.setStyleSheet(TABLE_STYLE)
        self.latency_table.setHorizontalHeaderLabels(["Etape", "Temps moyen (ms)"])
        self.latency_table.verticalHeader().setVisible(False)
        self.latency_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        latency_lay.addWidget(self.latency_table)
        self.latency_total_lbl = QLabel("Aucune mesure effectuee pour l'instant.")
        self.latency_total_lbl.setStyleSheet("font-weight:700;")
        latency_lay.addWidget(self.latency_total_lbl)
        top_row.addWidget(latency, stretch=1)

        outer.addLayout(top_row)

        cascade, cascade_lay = _card("CASCADE SPECTRALE -- 4 BANDES (synthetique)", "#34D399")
        bands_row = QHBoxLayout()
        self.band_charts = []
        self.band_frames = []
        for name, freq in BANDS:
            band_box, band_box_lay = _card(f"{name} ({freq:g} MHz)", "#29A9FF")
            chart = SpectrumChart()
            chart.setMinimumHeight(110)
            band_box_lay.addWidget(chart)
            self.band_charts.append(chart)
            self.band_frames.append(band_box)
            bands_row.addWidget(band_box)
        cascade_lay.addLayout(bands_row, 1)
        outer.addWidget(cascade, stretch=1)

        self._fhss_timer = QTimer(self)
        self._fhss_timer.setInterval(900)
        self._fhss_timer.timeout.connect(self._on_fhss_tick)
        self._fhss_active_idx = 0

        self._on_rf_gain_changed()
        return w

    def _on_rf_gain_changed(self, *_args):
        lna = self.lna_slider.value()
        vga = self.vga_slider.value()
        self.lna_lbl.setText(f"Gain LNA : {lna} dB (plage HackRF One : 0-40 dB)")
        self.vga_lbl.setText(f"Gain VGA : {vga} dB (plage HackRF One : 0-62 dB)")
        intensity = 0.5 + (lna + vga) / 100.0
        kind = self.rf_state_box.currentText()
        for chart in self.band_charts:
            chart.set_spectrum(gen_spectrum(kind, intensity), kind)

    def _on_fhss_toggled(self, checked: bool):
        if checked:
            self._fhss_timer.start()
            self._audit_record(self.role, "Activer FHSS (Labo RF)", "Sauts de frequence anti-brouillage actives")
        else:
            self._fhss_timer.stop()
            for frame in self.band_frames:
                frame.setStyleSheet(CARD_STYLE.format(c="#29A9FF"))
            self._audit_record(self.role, "Desactiver FHSS (Labo RF)", "Retour en frequence fixe")

    def _on_fhss_tick(self):
        for i, frame in enumerate(self.band_frames):
            if i == self._fhss_active_idx:
                frame.setStyleSheet(CARD_STYLE.format(c="#29A9FF") +
                                     "QFrame{border:2px solid #34D399;}")
            else:
                frame.setStyleSheet(CARD_STYLE.format(c="#29A9FF"))
        name, _freq = BANDS[self._fhss_active_idx]
        self.status_bar.setText(f"FHSS : saut vers {name}")
        self._fhss_active_idx = (self._fhss_active_idx + 1) % len(BANDS)

    def _on_measure_latency(self):
        result = measure_latency_budget(n_trials=30)
        self.latency_table.setRowCount(len(result["rows"]))
        for row, (name, ms) in enumerate(result["rows"]):
            self.latency_table.setItem(row, 0, QTableWidgetItem(name))
            self.latency_table.setItem(row, 1, QTableWidgetItem(f"{ms:.3f}"))
        self.latency_total_lbl.setText(
            f"Total logiciel mesure sur cette machine : {result['total_ms']:.3f} ms "
            f"(moyenne sur {result['n_trials']} essais) -- latence materielle SDR/USB non incluse, "
            f"aucun HackRF connecte ici.")
        self._audit_record(self.role, "Mesurer le budget de latence (Labo RF)",
                            f"Total {result['total_ms']:.3f} ms sur {result['n_trials']} essais")

    # ------------------------------------------------------------------ #
    SITE_SCENARIOS = [
        ("Site industriel (interieur, courte portee)", 5, -60, "2400"),
        ("Terrain ouvert / peripherie (longue portee)", 5, -72, "433"),
        ("Zone dangereuse / sinistree (portee maximale)", 3, -80, "433"),
    ]

    def _build_site_flotte_tab(self) -> QWidget:
        w = QWidget()
        outer = QHBoxLayout(w)

        left, left_lay = _card("SCENARIOS OPERATIONNELS (illustratifs)", "#34D399")
        note = QLabel("Scenarios d'illustration pour configurer rapidement le simulateur selon "
                       "le type de terrain -- ce ne sont pas des releves de terrain du projet, "
                       "seulement des points de depart raisonnables pour la demonstration.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#8291AC;")
        left_lay.addWidget(note)
        for name, drone_count, base_signal, freq in self.SITE_SCENARIOS:
            btn = QPushButton(f"▶ {name}")
            btn.clicked.connect(lambda _c=False, dc=drone_count, bs=base_signal, fr=freq:
                                 self._apply_site_scenario(dc, bs, fr))
            left_lay.addWidget(btn)
        left_lay.addSpacing(10)

        fleet_card, fleet_lay = _card("FLOTTE SUR LE SITE (donnees reelles du moteur)", "#29A9FF")
        self.site_fleet_map = FleetMap()
        self.site_fleet_map.setMinimumHeight(220)
        fleet_lay.addWidget(self.site_fleet_map)
        row = QHBoxLayout()
        self.site_spoof_drone_box = QSpinBox()
        self.site_spoof_drone_box.setRange(1, 8)
        row.addWidget(QLabel("Drone a tester :"))
        row.addWidget(self.site_spoof_drone_box)
        btn_spoof = QPushButton("🎯 Simuler un spoofing GPS sur ce site")
        btn_spoof.clicked.connect(self._on_site_spoof_test)
        row.addWidget(btn_spoof)
        fleet_lay.addLayout(row)
        left_lay.addWidget(fleet_card, stretch=1)
        outer.addWidget(left, stretch=1)

        right, right_lay = _card("CALCULATEUR DE BUDGET DE LIAISON (FSPL)", "#F0B429")
        note2 = QLabel("Formule de Friis en espace libre : FSPL(dB) = 20·log10(d_km) + "
                        "20·log10(f_MHz) + 32.44 -- calcul physique reel, pas une estimation "
                        "inventee. N'inclut pas les pertes par obstacles/vegetation/multi-trajets.")
        note2.setWordWrap(True)
        note2.setStyleSheet("color:#8291AC;")
        right_lay.addWidget(note2)

        grid = QGridLayout()
        self.lb_freq_box = QComboBox()
        self.lb_freq_box.addItems(["433 MHz (LoRa)", "2400 MHz (Wi-Fi 2,4 GHz)", "5800 MHz (Wi-Fi 5,8 GHz)"])
        self.lb_dist_box = QDoubleSpinBox()
        self.lb_dist_box.setRange(0.01, 50.0)
        self.lb_dist_box.setValue(1.0)
        self.lb_dist_box.setSuffix(" km")
        self.lb_tx_power_box = QDoubleSpinBox()
        self.lb_tx_power_box.setRange(-10, 36)
        self.lb_tx_power_box.setValue(20.0)
        self.lb_tx_power_box.setSuffix(" dBm")
        self.lb_tx_gain_box = QDoubleSpinBox()
        self.lb_tx_gain_box.setRange(0, 20)
        self.lb_tx_gain_box.setValue(2.0)
        self.lb_tx_gain_box.setSuffix(" dBi")
        self.lb_rx_gain_box = QDoubleSpinBox()
        self.lb_rx_gain_box.setRange(0, 20)
        self.lb_rx_gain_box.setValue(2.0)
        self.lb_rx_gain_box.setSuffix(" dBi")
        self.lb_rx_sens_box = QDoubleSpinBox()
        self.lb_rx_sens_box.setRange(-130, -60)
        self.lb_rx_sens_box.setValue(-100.0)
        self.lb_rx_sens_box.setSuffix(" dBm")
        for label, widget in (("Frequence :", self.lb_freq_box), ("Distance :", self.lb_dist_box),
                               ("Puissance TX :", self.lb_tx_power_box), ("Gain antenne TX :", self.lb_tx_gain_box),
                               ("Gain antenne RX :", self.lb_rx_gain_box), ("Sensibilite RX :", self.lb_rx_sens_box)):
            r = grid.rowCount()
            grid.addWidget(QLabel(label), r, 0)
            grid.addWidget(widget, r, 1)
        right_lay.addLayout(grid)

        for widget in (self.lb_freq_box, self.lb_dist_box, self.lb_tx_power_box,
                       self.lb_tx_gain_box, self.lb_rx_gain_box, self.lb_rx_sens_box):
            if isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(self._on_link_budget_changed)
            else:
                widget.valueChanged.connect(self._on_link_budget_changed)

        self.lb_result_lbl = QLabel()
        self.lb_result_lbl.setWordWrap(True)
        self.lb_result_lbl.setStyleSheet("font-weight:700;padding-top:8px;")
        right_lay.addWidget(self.lb_result_lbl)
        right_lay.addStretch(1)
        outer.addWidget(right, stretch=1)

        self._on_link_budget_changed()
        return w

    def _apply_site_scenario(self, drone_count: int, base_signal: int, freq_mhz: str):
        self.engine.set_drone_count(drone_count)
        self.engine.cfg.base_signal = base_signal
        idx = {"433": 0, "2400": 1, "5800": 2}.get(freq_mhz, 0)
        self.lb_freq_box.setCurrentIndex(idx)
        self.drone_count_box.setValue(drone_count)
        self._audit_record(self.role, "Appliquer un scenario Site & flotte",
                            f"{drone_count} drones, signal de base {base_signal} dBm, {freq_mhz} MHz")

    def _on_site_spoof_test(self):
        idx = self.site_spoof_drone_box.value() - 1
        self.engine.trigger_attack("spoof", intensity=2, target_idx=idx)

    def _on_link_budget_changed(self, *_args):
        freq_mhz = [433.0, 2400.0, 5800.0][self.lb_freq_box.currentIndex()]
        result = link_budget(
            distance_km=self.lb_dist_box.value(), freq_mhz=freq_mhz,
            tx_power_dbm=self.lb_tx_power_box.value(), tx_gain_dbi=self.lb_tx_gain_box.value(),
            rx_gain_dbi=self.lb_rx_gain_box.value(), rx_sensitivity_dbm=self.lb_rx_sens_box.value())
        status = ("✅ Liaison fermee" if result.link_closes else "❌ Liaison non fermee")
        color = "#22C55E" if result.link_closes else "#F0453D"
        self.lb_result_lbl.setStyleSheet(f"font-weight:700;padding-top:8px;color:{color};")
        self.lb_result_lbl.setText(
            f"FSPL : {result.fspl_db} dB | Puissance recue : {result.received_dbm} dBm | "
            f"Marge : {result.margin_db} dB -- {status}<br>"
            f"Portee maximale estimee (a ce budget) : {result.max_range_km} km")

    # ------------------------------------------------------------------ #
    def _build_incidents_tab(self) -> QWidget:
        w = QWidget()
        outer = QHBoxLayout(w)

        left, left_lay = _card("REGISTRE DES INCIDENTS (reel)", "#F0453D")
        note = QLabel("Chaque ligne correspond a une detection ou une action reellement survenue "
                       "dans ce moteur (simulation manuelle ou detection automatique) -- aucun "
                       "incident n'est preremplis ou invente.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#8291AC;")
        left_lay.addWidget(note)

        self.incidents_table = QTableWidget(0, 6)
        self.incidents_table.setStyleSheet(TABLE_STYLE)
        self.incidents_table.setHorizontalHeaderLabels(
            ["#", "Type", "Drone", "Confiance", "Statut", "Ouvert le"])
        self.incidents_table.verticalHeader().setVisible(False)
        self.incidents_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.incidents_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.incidents_table.itemSelectionChanged.connect(self._on_incident_selected)
        left_lay.addWidget(self.incidents_table, stretch=1)
        outer.addWidget(left, stretch=1)

        right, right_lay = _card("DETAIL DE L'INCIDENT", "#60A5FA")
        self.incident_detail_lbl = QLabel("Selectionnez un incident dans le registre.")
        self.incident_detail_lbl.setWordWrap(True)
        right_lay.addWidget(self.incident_detail_lbl)

        self.incident_spectrum_chart = SpectrumChart()
        self.incident_spectrum_chart.setMinimumHeight(140)
        right_lay.addWidget(self.incident_spectrum_chart)

        self.incident_timeline_list = QListWidget()
        right_lay.addWidget(self.incident_timeline_list, stretch=1)

        btn_row = QHBoxLayout()
        self.btn_close_incident = QPushButton("✅ Cloturer l'incident")
        self.btn_close_incident.clicked.connect(self._on_close_incident)
        btn_row.addWidget(self.btn_close_incident)
        self.btn_export_incident = QPushButton("💾 Exporter le rapport (HTML)")
        self.btn_export_incident.clicked.connect(self._on_export_incident_report)
        btn_row.addWidget(self.btn_export_incident)
        right_lay.addLayout(btn_row)
        outer.addWidget(right, stretch=1)

        self._refresh_incidents_table()
        return w

    def _refresh_incidents_table(self):
        tbl = getattr(self, "incidents_table", None)
        if tbl is None:
            return
        prev_selected = self._selected_incident_id()
        incidents = self.engine.incidents
        tbl.setRowCount(len(incidents))
        for row, inc in enumerate(incidents):
            drone_txt = f"DR-00{inc['drone_idx'] + 1}" if inc["drone_idx"] >= 0 else "Flotte"
            values = [str(inc["id"]), inc["kind"], drone_txt, f"{inc['confidence']}%",
                      inc["status"], inc["opened_at"]]
            for col, val in enumerate(values):
                item = QTableWidgetItem(val)
                if inc["status"] == "ouvert":
                    item.setForeground(QColor("#F0453D" if inc["kind"] != "jam" else "#F0B429"))
                tbl.setItem(row, col, item)
        if prev_selected is not None:
            for row, inc in enumerate(incidents):
                if inc["id"] == prev_selected:
                    tbl.selectRow(row)
                    break

    def _selected_incident_id(self) -> Optional[int]:
        rows = self.incidents_table.selectionModel().selectedRows() if self.incidents_table.selectionModel() else []
        if not rows:
            return None
        item = self.incidents_table.item(rows[0].row(), 0)
        return int(item.text()) if item else None

    def _find_incident(self, incident_id: int) -> Optional[dict]:
        return next((i for i in self.engine.incidents if i["id"] == incident_id), None)

    def _on_incident_selected(self):
        incident_id = self._selected_incident_id()
        inc = self._find_incident(incident_id) if incident_id is not None else None
        if inc is None:
            self.incident_detail_lbl.setText("Selectionnez un incident dans le registre.")
            self.incident_timeline_list.clear()
            self.incident_spectrum_chart.set_spectrum([], "normal")
            return
        drone_txt = f"DR-00{inc['drone_idx'] + 1}" if inc["drone_idx"] >= 0 else "Flotte entiere"
        self.incident_detail_lbl.setText(
            f"<b>Incident #{inc['id']}</b> -- {inc['kind']}<br>"
            f"Drone : {drone_txt} | Confiance : {inc['confidence']}%<br>"
            f"Statut : {inc['status']} | Source : {inc['source']}<br>"
            f"Ouvert : {inc['opened_at']} | Cloture : {inc['closed_at'] or '--'}")
        self.incident_timeline_list.clear()
        for row in inc["timeline"]:
            self.incident_timeline_list.addItem(f"{row['t']} — {row['event']}")
        if inc["spectrum"]:
            self.incident_spectrum_chart.set_spectrum(inc["spectrum"], inc["kind"])
        else:
            self.incident_spectrum_chart.set_spectrum([], "normal")

    def _on_close_incident(self):
        incident_id = self._selected_incident_id()
        if incident_id is None:
            return
        self._guarded("Cloturer un incident", lambda: self._do_close_incident(incident_id))

    def _do_close_incident(self, incident_id: int):
        self.engine.close_incident(incident_id)
        self._on_incident_selected()

    def _on_export_incident_report(self):
        incident_id = self._selected_incident_id()
        if incident_id is None:
            QMessageBox.warning(self, "Aucune selection", "Selectionnez un incident a exporter.")
            return
        html = self.engine.incident_report_html(incident_id)
        if html is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Exporter le rapport d'incident", f"incident_{incident_id}.html", "HTML (*.html)")
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        QMessageBox.information(self, "Export reussi", f"Rapport d'incident exporte vers :\n{path}")

    # ------------------------------------------------------------------ #
    def _build_ia_validation_tab(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)

        info, info_lay = _card("MODELE", "#60A5FA")
        info_txt = QLabel(
            "<b>Modele de reference (dossier Guardian Station)</b> : LSTM entraine, "
            "exactitude rapportee 96.8% sur jeu de validation du projet -- <u>non deploye ici</u>.<br>"
            "<b>Moteur reellement actif dans cette IHM</b> : detecteur a seuils/regles "
            "(analyze_spectrum), aucun reseau de neurones entraine n'est charge -- il n'y a "
            "pas de HackRF ni de SDR connecte a cette session.")
        info_txt.setWordWrap(True)
        info_lay.addWidget(info_txt)
        outer.addWidget(info)

        batch, batch_lay = _card("VALIDATION PAR LOT (spectres synthetiques)", "#F0B429")
        note = QLabel("Genere des spectres synthetiques normal/spoof/jam (gen_spectrum) et les "
                       "fait classer par le detecteur a regles reellement execute ici. La matrice "
                       "ci-dessous est un calcul reel sur donnees synthetiques -- ce n'est pas une "
                       "validation sur donnees de terrain, et pas le LSTM du dossier.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#8291AC;")
        batch_lay.addWidget(note)

        row = QHBoxLayout()
        self.ia_n_box = QSpinBox()
        self.ia_n_box.setRange(5, 200)
        self.ia_n_box.setValue(20)
        row.addWidget(QLabel("Echantillons par classe :"))
        row.addWidget(self.ia_n_box)
        btn_run = QPushButton("▶ Lancer la validation")
        btn_run.clicked.connect(self._on_run_validation)
        row.addWidget(btn_run)
        row.addStretch(1)
        batch_lay.addLayout(row)

        self.ia_accuracy_lbl = QLabel("Aucun lot execute pour l'instant.")
        self.ia_accuracy_lbl.setStyleSheet("font-weight:700;")
        batch_lay.addWidget(self.ia_accuracy_lbl)

        self.ia_confusion_table = QTableWidget(3, 4)
        self.ia_confusion_table.setStyleSheet(TABLE_STYLE)
        self.ia_confusion_table.setHorizontalHeaderLabels(["Verite \\ Predit", "normal", "spoof/multi", "jam"])
        self.ia_confusion_table.verticalHeader().setVisible(False)
        self.ia_confusion_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for r, kind in enumerate(("normal", "spoof", "jam")):
            self.ia_confusion_table.setItem(r, 0, QTableWidgetItem(kind))
        batch_lay.addWidget(self.ia_confusion_table)
        outer.addWidget(batch, stretch=1)
        return w

    def _on_run_validation(self):
        result = run_validation_batch(n_per_class=self.ia_n_box.value())
        self.ia_accuracy_lbl.setText(
            f"Exactitude sur ce lot synthetique : {result['accuracy']}% "
            f"({result['total']} echantillons, {result['n_per_class']} par classe) -- "
            f"detecteur a regles, PAS le LSTM entraine du dossier.")
        confusion = result["confusion"]
        for r, truth in enumerate(("normal", "spoof", "jam")):
            row = confusion[truth]
            self.ia_confusion_table.setItem(r, 1, QTableWidgetItem(str(row.get("normal", 0))))
            self.ia_confusion_table.setItem(
                r, 2, QTableWidgetItem(str(row.get("spoof", 0) + row.get("multi", 0))))
            self.ia_confusion_table.setItem(r, 3, QTableWidgetItem(str(row.get("jam", 0))))
        self._audit_record(self.role, "Validation IA (lot synthetique)",
                            f"Exactitude {result['accuracy']}% sur {result['total']} echantillons")

    # ------------------------------------------------------------------ #
    def _build_administration_tab(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)

        matrix, matrix_lay = _card("MATRICE DES ROLES ET PERMISSIONS", "#A78BFA")
        tbl = QTableWidget(len(PERMISSIONS), 2)
        tbl.setStyleSheet(TABLE_STYLE)
        tbl.setHorizontalHeaderLabels(["Action", "Role minimum requis"])
        tbl.verticalHeader().setVisible(False)
        tbl.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for row, (action, level) in enumerate(PERMISSIONS.items()):
            tbl.setItem(row, 0, QTableWidgetItem(action))
            tbl.setItem(row, 1, QTableWidgetItem(ROLES[level]))
        tbl.setMaximumHeight(220)
        matrix_lay.addWidget(tbl)
        outer.addWidget(matrix)

        audit, audit_lay = _card("JOURNAL D'AUDIT (chaine SHA-256)", "#34D399")
        btn_row = QHBoxLayout()
        btn_verify = QPushButton("🔍 Verifier l'integrite de la chaine")
        btn_verify.clicked.connect(self._on_verify_audit)
        btn_row.addWidget(btn_verify)
        btn_tamper = QPushButton("⚠ Demo : falsifier une entree")
        btn_tamper.setToolTip("Modifie une entree sans recalculer son empreinte, pour montrer "
                               "que la verification detecte la falsification.")
        btn_tamper.clicked.connect(self._on_tamper_demo)
        btn_row.addWidget(btn_tamper)
        btn_export = QPushButton("💾 Exporter le journal de session (JSON)")
        btn_export.clicked.connect(self._on_export_session_log)
        btn_row.addWidget(btn_export)
        btn_row.addStretch(1)
        audit_lay.addLayout(btn_row)

        self.audit_verify_lbl = QLabel("Chaine non verifiee pour l'instant.")
        audit_lay.addWidget(self.audit_verify_lbl)

        self.audit_table = QTableWidget(0, 5)
        self.audit_table.setStyleSheet(TABLE_STYLE)
        self.audit_table.setHorizontalHeaderLabels(["#", "Role", "Action", "Detail", "Resultat"])
        self.audit_table.verticalHeader().setVisible(False)
        self.audit_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        audit_lay.addWidget(self.audit_table)
        outer.addWidget(audit, stretch=1)

        self._refresh_admin_audit_table()
        return w

    def _on_verify_audit(self):
        ok = self.engine.audit.verify()
        if ok:
            self.audit_verify_lbl.setText("✅ Chaine d'audit intacte -- aucune entree alteree.")
            self.audit_verify_lbl.setStyleSheet("color:#22C55E;font-weight:700;")
        else:
            self.audit_verify_lbl.setText("❌ Chaine d'audit ROMPUE -- une entree a ete modifiee "
                                           "apres coup.")
            self.audit_verify_lbl.setStyleSheet("color:#F0453D;font-weight:700;")

    def _on_tamper_demo(self):
        if self.engine.audit.entries:
            self.engine.audit.tamper_demo(0)
            self._refresh_admin_audit_table()
            self._on_verify_audit()

    def _on_export_session_log(self):
        path, _ = QFileDialog.getSaveFileName(self, "Exporter le journal de session", "session_guardian.json",
                                               "JSON (*.json)")
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.engine.export_session_log())
        QMessageBox.information(self, "Export reussi", f"Journal de session exporte vers :\n{path}")

    # ------------------------------------------------------------------ #
    def _build_supervision_tab(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)

        row1 = QHBoxLayout()
        f, lay = _card("ETAT DRONES", "#22C55E")
        self.lbl_fleet = QLabel("5 drones actifs — Connecte")
        self.lbl_fleet_signal = QLabel("Signal moy. -65 dBm")
        lay.addWidget(self.lbl_fleet)
        lay.addWidget(self.lbl_fleet_signal)
        row1.addWidget(f)

        f, lay = _card("NIVEAU RISQUE", "#FF7A1A")
        self.risk_gauge = RiskGauge()
        self.lbl_risk_pct = QLabel("12%")
        self.lbl_risk_pct.setStyleSheet("font-size:20px;font-weight:800;color:#22C55E;")
        lay.addWidget(self.risk_gauge)
        lay.addWidget(self.lbl_risk_pct)
        row1.addWidget(f)

        f, lay = _card("IA (demo a regles)", "#29A9FF")
        self.lbl_ia_label = QLabel("Classification : normal")
        self.lbl_ia_lat = QLabel("Latence : -- ms")
        note = QLabel("Detecteur a seuils -- pas le LSTM entraine du dossier (pas de HackRF ici)")
        note.setStyleSheet("color:#5C6884;font-size:10px;")
        note.setWordWrap(True)
        lay.addWidget(self.lbl_ia_label)
        lay.addWidget(self.lbl_ia_lat)
        lay.addWidget(note)
        row1.addWidget(f)

        f, lay = _card("CHIFFREMENT", "#9B6BF2")
        self.lbl_crypto = QLabel("AES-256-GCM — ACTIF")
        self.lbl_key_timer = QLabel("Cle renouvelee dans 342s")
        lay.addWidget(self.lbl_crypto)
        lay.addWidget(self.lbl_key_timer)
        row1.addWidget(f)
        outer.addLayout(row1)

        row2 = QHBoxLayout()
        f, lay = _card("ALERTES EN DIRECT", "#F0453D")
        self.alerts_list = QListWidget()
        lay.addWidget(self.alerts_list)
        row2.addWidget(f, stretch=1)

        f, lay = _card("SPECTRE RF — TEMPS REEL (synthetique)", "#22C55E")
        self.spectrum_chart = SpectrumChart()
        lay.addWidget(self.spectrum_chart)
        row2.addWidget(f, stretch=1)
        outer.addLayout(row2, stretch=1)

        row3 = QHBoxLayout()
        f, lay = _card("LOCALISATION DES DRONES", "#29A9FF")
        self.fleet_map = FleetMap()
        lay.addWidget(self.fleet_map)
        row3.addWidget(f, stretch=1)

        f, lay = _card("HISTORIQUE DES ATTAQUES", "#EAF0FA")
        self.history_bars = HistoryBars()
        lay.addWidget(self.history_bars)
        row3.addWidget(f, stretch=1)
        outer.addLayout(row3, stretch=1)

        return w

    def _refresh_static_cards(self):
        self.history_bars.set_counts(self.engine.hist_counts)
        self.fleet_map.set_data(self.engine.drones, -1)

    # -- panneau de controle --------------------------------------------- #
    def _build_control_panel(self) -> QFrame:
        frame = QFrame()
        frame.setStyleSheet("QFrame{background:#0D1626;border:1px solid #1B2740;border-radius:10px;}"
                             "QLabel{color:#8291AC;}")
        tabs = QTabWidget()
        lay = QVBoxLayout(frame)
        lay.addWidget(tabs)

        # -- Simulation --
        sim = QWidget()
        sim_lay = QVBoxLayout(sim)
        row = QHBoxLayout()
        row.addWidget(QLabel("Mode de base :"))
        self.mode_box = QComboBox()
        self.mode_box.addItems(["Automatique (realiste)", "Figer — Mission normale",
                                 "Figer — GPS Spoofing", "Figer — RF Jamming"])
        self.mode_box.currentIndexChanged.connect(self._on_mode_changed)
        row.addWidget(self.mode_box)
        row.addWidget(QLabel("Vitesse :"))
        self.speed_box = QComboBox()
        self.speed_box.addItems(["0.5x", "1x", "2x", "4x", "8x"])
        self.speed_box.setCurrentIndex(2)
        self.speed_box.currentTextChanged.connect(self._on_speed_changed)
        row.addWidget(self.speed_box)
        sim_lay.addLayout(row)
        btn_reset = QPushButton("🔄 Reinitialiser le systeme")
        btn_reset.clicked.connect(self._on_reset)
        sim_lay.addWidget(btn_reset)
        tabs.addTab(sim, "🎮 Simulation")

        # -- Simulateur d'attaques --
        atk = QWidget()
        atk_lay = QVBoxLayout(atk)
        for type_, meta in ATTACK_META.items():
            row = QHBoxLayout()
            btn_trigger = QPushButton(f"Declencher : {meta['label']}")
            btn_trigger.clicked.connect(lambda _c=False, t=type_: self.engine.trigger_attack(t))
            btn_resolve = QPushButton("Resoudre")
            btn_resolve.clicked.connect(lambda _c=False, t=type_: self.engine.resolve_attack(t))
            row.addWidget(btn_trigger)
            row.addWidget(btn_resolve)
            atk_lay.addLayout(row)
        btn_stop_all = QPushButton("⏹ Arreter toutes les attaques en cours")
        btn_stop_all.clicked.connect(self.engine.stop_all_attacks)
        atk_lay.addWidget(btn_stop_all)
        tabs.addTab(atk, "🎯 Simulateur d'attaques")

        # -- Flotte --
        fleet = QWidget()
        fleet_lay = QVBoxLayout(fleet)
        row = QHBoxLayout()
        row.addWidget(QLabel("Nombre de drones actifs :"))
        self.drone_count_box = QSpinBox()
        self.drone_count_box.setRange(3, 8)
        self.drone_count_box.setValue(5)
        self.drone_count_box.valueChanged.connect(self.engine.set_drone_count)
        row.addWidget(self.drone_count_box)
        fleet_lay.addLayout(row)
        tabs.addTab(fleet, "🚁 Flotte")

        # -- Systeme --
        sysw = QWidget()
        sys_lay = QVBoxLayout(sysw)
        self.enc_check = QCheckBox("Chiffrement AES-256-GCM actif")
        self.enc_check.setChecked(True)
        self.enc_check.toggled.connect(self._on_enc_toggled)
        sys_lay.addWidget(self.enc_check)
        btn_force_key = QPushButton("🔑 Forcer le renouvellement de cle")
        btn_force_key.clicked.connect(self.engine.force_key_rotation)
        sys_lay.addWidget(btn_force_key)
        tabs.addTab(sysw, "⚙️ Systeme")

        # -- Actions temps reel --
        act = QWidget()
        act_lay = QVBoxLayout(act)
        self.btn_emergency = QPushButton("🛑 ARRET D'URGENCE — Atterrissage de la flotte")
        self.btn_emergency.setStyleSheet("background:#F0453D;color:white;font-weight:700;padding:8px;")
        self.btn_emergency.clicked.connect(self._on_emergency_clicked)
        act_lay.addWidget(self.btn_emergency)
        btn_ack = QPushButton("✅ Acquitter toutes les alertes")
        btn_ack.clicked.connect(lambda: self.alerts_list.clear())
        act_lay.addWidget(btn_ack)
        tabs.addTab(act, "🚨 Actions temps reel")

        return frame

    def _toggle_controls(self, checked: bool):
        self.control_panel.setVisible(checked)

    # -- handlers --------------------------------------------------------- #
    def _on_role_changed(self, role: str):
        self.role = role
        self._apply_role_gating()
        self._audit_record(self.role, "Changement de role", f"Role actif : {role}")

    def _audit_record(self, role: str, action: str, detail: str, result: str = "autorise"):
        self.engine.audit.record(role, action, detail, result=result)
        self._refresh_admin_audit_table()

    def _apply_role_gating(self):
        level = ROLES.index(self.role)
        self.btn_emergency.setEnabled(level >= PERMISSIONS["Arret d'urgence"])
        # Les autres boutons geres par action (voir _guarded)

    def _guarded(self, action: str, fn):
        level = ROLES.index(self.role)
        if level < PERMISSIONS.get(action, 0):
            self._audit_record(self.role, action, "Refuse (role insuffisant)", result="refuse")
            self.engine.push_alert("yellow", "Action refusee",
                                    f"'{action}' necessite au moins le role "
                                    f"{ROLES[PERMISSIONS[action]]}.")
            return
        self._audit_record(self.role, action, "Execute")
        fn()

    def _refresh_admin_audit_table(self):
        tbl = getattr(self, "audit_table", None)
        if tbl is None:
            return
        entries = self.engine.audit.entries[-200:]
        tbl.setRowCount(len(entries))
        for row, e in enumerate(reversed(entries)):
            for col, key in enumerate(("i", "role", "action", "detail", "result")):
                item = QTableWidgetItem(str(e.get(key, "")))
                if key == "result" and e.get(key) == "refuse":
                    item.setForeground(QColor("#F0453D"))
                tbl.setItem(row, col, item)

    def _on_mode_changed(self, idx: int):
        self.engine.cfg.mode = ["auto", "normal", "spoof", "jam"][idx]

    def _on_speed_changed(self, text: str):
        self.engine.set_speed(float(text.replace("x", "")))

    def _on_reset(self):
        self._guarded("Reinitialiser le systeme", self._do_reset)

    def _do_reset(self):
        self.engine.set_drone_count(self.engine.cfg.drone_count)
        self.engine.stop_all_attacks()
        self.alerts_list.clear()

    def _on_enc_toggled(self, checked: bool):
        self.engine.cfg.encryption_enabled = checked
        self.lbl_crypto.setText(f"AES-256-GCM — {'ACTIF' if checked else 'DESACTIVE'}")

    def _on_emergency_clicked(self):
        self._guarded("Arret d'urgence", self._do_emergency)

    def _do_emergency(self):
        self.engine.emergency_stop()
        self.emergency_banner.show()
        self.emergency_requested.emit()
        QTimer.singleShot(6000, self.emergency_banner.hide)

    # -- mises a jour venant du moteur ------------------------------------- #
    def _on_tick(self, data: dict):
        analysis = data["analysis"]
        label = data["label"]
        risk = data["risk"]
        self.risk_gauge.set_risk(risk)
        color = "#22C55E" if risk < self.engine.cfg.risk_low else (
            "#F0B429" if risk < self.engine.cfg.risk_high else "#F0453D")
        self.lbl_risk_pct.setText(f"{risk}%")
        self.lbl_risk_pct.setStyleSheet(f"font-size:20px;font-weight:800;color:{color};")

        self.lbl_ia_label.setText(f"Classification : {label}")
        self.lbl_ia_lat.setText(f"Latence : {analysis.latency_ms:.2f} ms")

        self.spectrum_chart.set_spectrum(analysis.spectrum, label)
        self.fleet_map.set_data(self.engine.drones, data["alert_drone_idx"])
        self.history_bars.set_counts(self.engine.hist_counts)

        conn_txt = "Connecte" if label == "normal" else ("Instable" if label == "jam" else "Alerte")
        self.lbl_fleet.setText(f"{self.engine.cfg.drone_count} drones actifs — {conn_txt}")
        self.lbl_fleet_signal.setText(f"Signal moy. {data['signal_dbm']} dBm")
        self.lbl_key_timer.setText(f"Cle renouvelee dans {self.engine.key_seconds}s")

        self.status_bar.setText(
            f"SYSTEME: {label.upper()}   |   DRONES: {self.engine.cfg.drone_count}/{self.engine.cfg.drone_count}"
            f"   |   SIGNAL: {data['signal_dbm']} dBm   |   Role actif: {self.role}")

    def _on_alert(self, level: str, title: str, detail: str):
        item = QListWidgetItem(f"{title} — {detail}")
        colors = {"red": "#F0453D", "yellow": "#F0B429", "green": "#22C55E"}
        item.setForeground(QColor(colors.get(level, "#EAF0FA")))
        self.alerts_list.insertItem(0, item)
        while self.alerts_list.count() > 100:
            self.alerts_list.takeItem(self.alerts_list.count() - 1)
