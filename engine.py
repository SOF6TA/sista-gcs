"""
Guardian Station -- moteur de detection RF (port fidele, en Python, du
moteur JavaScript du demonstrateur HTML "Guardian Station PRO" fourni par
l'utilisateur : genSpectrum / analyzeSpectrum / runCycle).

Honnetete methodologique (reprise telle quelle du dossier Guardian Station,
section 6.6, "Transparence methodologique") : ceci est un MOTEUR DE
DEMONSTRATION A REGLES qui genere un spectre RF synthetique (bruit gaussien
+ motifs spoofing/jamming) et le classe par seuils, PAS le reseau LSTM
entraine (96,8% de precision) du dossier -- celui-ci tournerait sur de
vraies trames MAVLink/IQ captees par un HackRF One, materiel absent ici.
Le moteur reel original etait deja construit ainsi (le dossier le dit
explicitement) : ce port n'invente donc rien de plus que l'original.

Aucun HackRF, aucune antenne SDR n'est pilote par ce module -- il n'y a pas
de materiel RF connecte a cette session. Toute la "lecture spectrale" est
une simulation, clairement etiquetee comme telle dans l'interface.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import time
from dataclasses import dataclass, field
from statistics import median
from typing import Dict, List, Optional

from PySide6.QtCore import QObject, QTimer, Signal

N_BINS = 96
GPS_BIN = N_BINS // 2
BASE_FLOOR = -108.0

ATTACK_META = {
    "spoof":     {"label": "GPS Spoofing", "color": "#F0453D", "hist_idx": 0},
    "jam":       {"label": "RF Jamming",   "color": "#FF7A1A", "hist_idx": 1},
    "injection": {"label": "Injection de commandes", "color": "#F0B429", "hist_idx": 2},
    "ddos":      {"label": "DDoS",         "color": "#2979FF", "hist_idx": 3},
}

ROLES = ["Operateur", "Superviseur", "Administrateur"]
# Permission minimale (index dans ROLES) requise pour chaque action.
PERMISSIONS = {
    "Acquitter les alertes": 0,
    "Arret d'urgence": 0,
    "Lancer une simulation d'attaque": 1,
    "Exporter des rapports": 1,
    "Cloturer un incident": 1,
    "Renouveler les cles": 2,
    "Reinitialiser le systeme": 2,
    "Modifier la configuration": 2,
}


def _clamp(v: float, a: float, b: float) -> float:
    return max(a, min(b, v))


def gen_spectrum(kind: str, intensity: float = 1.0) -> List[float]:
    """Genere un spectre RF synthetique de N_BINS points centre sur la
    bande GPS L1, avec un motif normal / spoofing / jamming -- port direct
    de genSpectrum() du demonstrateur JS."""
    arr = [BASE_FLOOR + random.gauss(0, 2.2) for _ in range(N_BINS)]
    if kind == "normal":
        arr[GPS_BIN] = -82 + random.gauss(0, 2)
        for d in range(1, 4):
            bump = 10 - d * 2.5
            arr[GPS_BIN - d] += bump
            arr[GPS_BIN + d] += bump
    elif kind == "spoof":
        n_peaks = 2 + round(random.random() * 2)
        for _ in range(n_peaks):
            off = round(random.gauss(0, 7))
            idx = int(_clamp(GPS_BIN + off, 0, N_BINS - 1))
            arr[idx] = -85 + random.gauss(0, 5) + random.random() * 8 * min(intensity, 2)
    elif kind == "jam":
        bump = (18 + random.gauss(0, 3)) * min(intensity, 2.2)
        for i in range(N_BINS):
            arr[i] += bump * (0.6 + 0.4 * random.random())
    return [_clamp(v, -120, -55) for v in arr]


def combine_spectra(a: List[float], b: List[float]) -> List[float]:
    return [max(x, y) for x, y in zip(a, b)]


@dataclass
class SpectrumAnalysis:
    label: str
    confidence: float
    risk: int
    floor: float
    spectrum: List[float]
    latency_ms: float
    spoof_confidence: float
    jam_confidence: float


def analyze_spectrum(spectrum: List[float]) -> SpectrumAnalysis:
    """Detecteur a seuils (pas un reseau entraine -- voir docstring du
    module) -- port direct de analyzeSpectrum() du demonstrateur JS."""
    t0 = time.perf_counter()
    floor = median(spectrum)
    tol = round(N_BINS * 0.18)
    peak_threshold = floor + 9
    clusters = cur_len = max_len = elevated_count = 0
    lo, hi = max(0, GPS_BIN - tol), min(N_BINS - 1, GPS_BIN + tol)
    for i in range(lo, hi + 1):
        if spectrum[i] > peak_threshold:
            cur_len += 1
            elevated_count += 1
            if cur_len == 1:
                clusters += 1
            max_len = max(max_len, cur_len)
        else:
            cur_len = 0
    spoof_signal = clusters >= 2 or max_len >= 4
    if spoof_signal:
        spoof_confidence = min(99, 55 + (clusters - 1) * 12 + (max_len - 2) * 6)
    else:
        spoof_confidence = 15 if elevated_count > 0 else 4

    win_size = 10
    max_win_mean = -999.0
    for start in range(0, N_BINS - win_size + 1):
        if start + win_size / 2 >= GPS_BIN - tol and start <= GPS_BIN + tol:
            continue
        m = sum(spectrum[start:start + win_size]) / win_size
        max_win_mean = max(max_win_mean, m)
    excess = max_win_mean - BASE_FLOOR
    jam_confidence = min(99, (excess - 9) * 6.2) if excess > 9 else max(0, excess * 0.9)

    label = "normal"
    confidence = max(6, min(20, (spoof_confidence + jam_confidence) * 0.1))
    if spoof_confidence >= 50 and spoof_confidence >= jam_confidence:
        label, confidence = "spoof", spoof_confidence
    elif jam_confidence >= 42 and jam_confidence > spoof_confidence:
        label, confidence = "jam", jam_confidence
    if spoof_confidence >= 50 and jam_confidence >= 42:
        label, confidence = "multi", max(spoof_confidence, jam_confidence)

    if label == "normal":
        risk = round(8 + random.random() * 10)
    else:
        risk = round(min(97, confidence * 0.95 + random.random() * 4))
    latency_ms = (time.perf_counter() - t0) * 1000
    return SpectrumAnalysis(label, round(confidence * 10) / 10, risk, floor, spectrum,
                             latency_ms, spoof_confidence, jam_confidence)


@dataclass
class LinkBudgetResult:
    fspl_db: float
    received_dbm: float
    margin_db: float
    link_closes: bool
    max_range_km: float


def fspl_db(distance_km: float, freq_mhz: float) -> float:
    """Affaiblissement en espace libre (formule de Friis en dB, d en km,
    f en MHz) -- physique reelle, pas une approximation inventee."""
    distance_km = max(distance_km, 1e-6)
    return 20 * math.log10(distance_km) + 20 * math.log10(freq_mhz) + 32.44


def link_budget(distance_km: float, freq_mhz: float, tx_power_dbm: float,
                 tx_gain_dbi: float, rx_gain_dbi: float, rx_sensitivity_dbm: float,
                 other_losses_db: float = 0.0) -> LinkBudgetResult:
    """Calcule la puissance recue et la marge de liaison reelles a partir
    des parametres donnes (budget de liaison classique radio)."""
    loss = fspl_db(distance_km, freq_mhz)
    received = tx_power_dbm + tx_gain_dbi + rx_gain_dbi - loss - other_losses_db
    margin = received - rx_sensitivity_dbm
    budget_db = tx_power_dbm + tx_gain_dbi + rx_gain_dbi - rx_sensitivity_dbm - other_losses_db
    max_range_km = 10 ** ((budget_db - 20 * math.log10(freq_mhz) - 32.44) / 20)
    return LinkBudgetResult(round(loss, 1), round(received, 1), round(margin, 1),
                             margin >= 0, round(max_range_km, 3))


BANDS = [
    ("GPS L1", 1575.42),
    ("LoRa 433", 433.0),
    ("Wi-Fi 2,4 GHz", 2400.0),
    ("Wi-Fi 5,8 GHz", 5800.0),
]


@dataclass
class RoiResult:
    total_investment_eur: float
    monthly_profit_total_eur: float
    annual_profit_total_eur: float
    payback_months: Optional[float]


def compute_roi(agents: int, cost_per_agent_eur: float, monthly_revenue_per_agent_eur: float,
                 monthly_opex_per_agent_eur: float) -> RoiResult:
    """Calcul financier reel (arithmetique simple) a partir des hypotheses
    fournies -- PAS un chiffre tire du dossier projet, et PAS une prevision
    validee : seulement le resultat du calcul applique aux hypotheses
    entrees ici, que l'utilisateur peut changer librement."""
    total_investment = agents * cost_per_agent_eur
    monthly_profit = agents * (monthly_revenue_per_agent_eur - monthly_opex_per_agent_eur)
    annual_profit = monthly_profit * 12
    payback = (total_investment / monthly_profit) if monthly_profit > 0 else None
    return RoiResult(round(total_investment, 2), round(monthly_profit, 2),
                      round(annual_profit, 2), round(payback, 1) if payback else None)


FINANCIAL_SCENARIOS = [
    ("Pessimiste", -0.10),
    ("Realiste", 0.05),
    ("Optimiste", 0.15),
    ("Stress (choc de marche)", -0.30),
]


def compute_financial_projection(agents: int, cost_per_agent_eur: float,
                                  monthly_revenue_per_agent_eur: float,
                                  monthly_opex_per_agent_eur: float) -> dict:
    """Projection sur 3 ans pour 4 scenarios de croissance annuelle du
    revenu (taux ci-dessus, illustratifs -- pas des taux mesures ou
    valides). Calcul reel : croissance composee annuelle appliquee au
    revenu mensuel par agent, couts d'exploitation supposes constants.
    PAS un plan financier audite -- un calculateur a hypotheses visibles
    et modifiables."""
    total_investment = agents * cost_per_agent_eur
    scenarios = {}
    for name, growth in FINANCIAL_SCENARIOS:
        revenue = monthly_revenue_per_agent_eur
        cumulative = -total_investment
        yearly = []
        for year in range(1, 4):
            annual_profit = agents * (revenue - monthly_opex_per_agent_eur) * 12
            cumulative += annual_profit
            yearly.append({"year": year, "revenue_per_agent": round(revenue, 2),
                            "annual_profit": round(annual_profit, 2),
                            "cumulative": round(cumulative, 2)})
            revenue *= (1 + growth)
        scenarios[name] = {"growth_rate": growth, "years": yearly}
    return {"total_investment_eur": round(total_investment, 2), "scenarios": scenarios}


def measure_latency_budget(n_trials: int = 30) -> dict:
    """Mesure REELLEMENT (time.perf_counter, moyenne sur n_trials) le temps
    logiciel de chaque etape de la chaine de traitement sur cette machine --
    PAS une valeur issue du dossier projet, et PAS la latence materielle d'un
    vrai HackRF/USB (aucun SDR connecte ici). Sert a illustrer ou se situe le
    cout logiciel, pas a reproduire le budget materiel du dossier (<120 ms au
    95e percentile rapporte sur le banc reel)."""
    stage_totals = {}
    audit_log = AuditLog()
    for _ in range(n_trials):
        t0 = time.perf_counter()
        spectra = [gen_spectrum("normal") for _ in BANDS]
        t1 = time.perf_counter()
        combined = spectra[0]
        for s in spectra[1:]:
            combined = combine_spectra(combined, s)
        t2 = time.perf_counter()
        analysis = analyze_spectrum(combined)
        t3 = time.perf_counter()
        _ = "spoof" if analysis.spoof_confidence > 50 else ("jam" if analysis.jam_confidence > 42 else "normal")
        t4 = time.perf_counter()
        payload = json.dumps({"label": analysis.label, "risk": analysis.risk,
                               "spectrum": combined}, ensure_ascii=False)
        t5 = time.perf_counter()
        audit_log.record("Administrateur", "tick", f"label={analysis.label}")
        t6 = time.perf_counter()
        _ = len(payload)  # simule l'etape d'affichage (acces aux donnees serialisees)
        t7 = time.perf_counter()

        stages = [
            ("1. Acquisition (4 bandes, synthetique)", (t1 - t0) * 1000),
            ("2. Fusion des spectres", (t2 - t1) * 1000),
            ("3. Detection (analyze_spectrum)", (t3 - t2) * 1000),
            ("4. Decision / classification", (t4 - t3) * 1000),
            ("5. Serialisation (JSON telemetrie)", (t5 - t4) * 1000),
            ("6. Audit (chaine SHA-256)", (t6 - t5) * 1000),
            ("7. Preparation affichage", (t7 - t6) * 1000),
        ]
        for name, ms in stages:
            stage_totals.setdefault(name, []).append(ms)

    rows = [(name, sum(values) / len(values)) for name, values in stage_totals.items()]
    total = sum(ms for _, ms in rows)
    return {"rows": rows, "total_ms": total, "n_trials": n_trials}


def run_validation_batch(n_per_class: int = 20) -> dict:
    """Lot de validation sur spectres SYNTHETIQUES (generes par gen_spectrum),
    classes par le detecteur a regles reellement execute ici (analyze_spectrum).
    Ce n'est PAS une validation sur un jeu de donnees reel de terrain, et ce
    n'est PAS le LSTM entraine (96.8%) du dossier -- uniquement le moteur de
    demonstration deploye dans cette IHM. Le resultat est un vrai calcul sur
    des donnees synthetiques, pas un chiffre invente."""
    kinds = ["normal", "spoof", "jam"]
    confusion = {truth: {pred: 0 for pred in kinds + ["multi"]} for truth in kinds}
    correct = 0
    total = 0
    for truth in kinds:
        for _ in range(n_per_class):
            spectrum = gen_spectrum(truth, intensity=1.0 + random.random())
            analysis = analyze_spectrum(spectrum)
            pred = analysis.label
            confusion[truth][pred if pred in confusion[truth] else "multi"] += 1
            total += 1
            # "multi" est compte correct si la verite est spoof ou jam (les deux
            # signatures peuvent legitimement cumuler dans le detecteur a regles).
            if pred == truth or (pred == "multi" and truth in ("spoof", "jam")):
                correct += 1
    accuracy = round(100 * correct / total, 1) if total else 0.0
    return {"confusion": confusion, "accuracy": accuracy, "n_per_class": n_per_class, "total": total}


@dataclass
class Drone:
    id: int
    x: float
    y: float
    lat: str
    lon: str
    status: str = "ok"


@dataclass
class GuardianConfig:
    mode: str = "auto"          # auto | normal | spoof | jam
    speed: float = 2.0
    drone_count: int = 5
    base_signal: int = -65
    risk_low: int = 25
    risk_high: int = 60
    encryption_enabled: bool = True


def _make_drones(count: int) -> List[Drone]:
    return [
        Drone(id=i, x=20 + random.random() * 60, y=15 + random.random() * 70,
              lat=f"{48.856 + random.random() * 0.002:.4f}",
              lon=f"{2.351 + random.random() * 0.002:.4f}")
        for i in range(count)
    ]


class AuditLog:
    """Journal d'audit chaine par hachage SHA-256 (chaque entree contient le
    hash de la precedente) -- port direct de la chaine d'audit du
    demonstrateur JS (sha256 custom cote JS ; ici hashlib, un vrai SHA-256)."""

    def __init__(self):
        self.entries: List[dict] = []

    def record(self, role: str, action: str, detail: str, result: str = "autorise") -> dict:
        prev_hash = self.entries[-1]["hash"] if self.entries else "0" * 64
        entry = {
            "i": len(self.entries),
            "t": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "role": role,
            "action": action,
            "detail": detail,
            "result": result,
            "prev": prev_hash,
        }
        payload = "|".join([str(entry["i"]), entry["t"], entry["role"], entry["action"],
                             entry["detail"], entry["result"], entry["prev"]])
        entry["hash"] = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        self.entries.append(entry)
        return entry

    def verify(self) -> bool:
        """Revalide toute la chaine -- renvoie False des la premiere rupture
        (hash recalcule different de celui stocke, ou chainage casse)."""
        prev_hash = "0" * 64
        for entry in self.entries:
            if entry["prev"] != prev_hash:
                return False
            payload = "|".join([str(entry["i"]), entry["t"], entry["role"], entry["action"],
                                 entry["detail"], entry["result"], entry["prev"]])
            if hashlib.sha256(payload.encode("utf-8")).hexdigest() != entry["hash"]:
                return False
            prev_hash = entry["hash"]
        return True

    def tamper_demo(self, index: int):
        """Modifie volontairement une entree pour la demonstration pedagogique
        du module Administration ("falsifier puis voir la chaine se rompre") :
        ne recalcule PAS le hash, pour que verify() la detecte."""
        if 0 <= index < len(self.entries):
            self.entries[index]["detail"] += " [ALTERE]"


class GuardianEngine(QObject):
    """Boucle de simulation complete (equivalent de runCycle() + son
    setInterval cote JS), pilotee par un QTimer Qt."""

    tick = Signal(object)              # SpectrumAnalysis
    alert_added = Signal(str, str, str)  # level(red|yellow|green), title, detail
    drones_changed = Signal(list)       # List[Drone]
    attack_state_changed = Signal(dict)  # activeAttacks courant
    incident_changed = Signal(dict)      # incident ouvert ou cloture (registre reel, pas simule)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cfg = GuardianConfig()
        self.drones: List[Drone] = _make_drones(self.cfg.drone_count)
        self.current_label = "normal"
        self.cycle_t = 0
        self.active_attacks: Dict[str, dict] = {}
        self.hist_counts = {"spoof": 15, "jam": 11, "injection": 8, "ddos": 6}
        self.alerts: List[dict] = []
        self.session_log: List[dict] = []
        self.incidents: List[dict] = []
        self._incident_seq = 0
        self.emergency_active = False
        self.key_seconds = 342
        self.audit = AuditLog()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self.run_cycle)
        self._apply_interval()

        self._key_timer = QTimer(self)
        self._key_timer.setInterval(1000)
        self._key_timer.timeout.connect(self._tick_key_timer)
        self._key_timer.start()

    # ------------------------------------------------------------------ #
    def _apply_interval(self):
        self._timer.stop()
        self._timer.start(int(3500 / max(0.25, self.cfg.speed)))

    def set_speed(self, speed: float):
        self.cfg.speed = speed
        self._apply_interval()

    def set_drone_count(self, count: int):
        self.cfg.drone_count = count
        self.drones = _make_drones(count)
        self.drones_changed.emit(self.drones)

    def _tick_key_timer(self):
        if self.cfg.encryption_enabled:
            self.key_seconds -= 1
            if self.key_seconds <= 0:
                self.key_seconds = 360
                self.push_alert("green", "Cle AES-256-GCM renouvelee",
                                 "Rotation automatique effectuee.")

    def force_key_rotation(self):
        self.key_seconds = 360
        self.push_alert("green", "Renouvellement de cle force", "Nouvelle cle AES-256-GCM active.")

    # -- alertes et historique ------------------------------------------ #
    def push_alert(self, level: str, title: str, detail: str):
        entry = {"t": time.strftime("%H:%M:%S"), "level": level, "title": title, "detail": detail}
        self.alerts.insert(0, entry)
        self.alerts = self.alerts[:200]
        self.alert_added.emit(level, title, detail)

    def log_event(self, kind: str, type_: str, extra: Optional[dict] = None):
        row = {"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "kind": kind, "type": type_}
        row.update(extra or {})
        self.session_log.append(row)
        self.session_log = self.session_log[-1000:]

    # -- registre d'incidents (reel : un incident existe toujours en reponse
    # a une detection ou une action reellement survenue dans ce moteur --
    # jamais un incident "de remplissage"). --------------------------------
    def _open_incident(self, kind: str, drone_idx: int, confidence: float,
                        spectrum: Optional[List[float]] = None, source: str = "detection") -> dict:
        self._incident_seq += 1
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        incident = {
            "id": self._incident_seq,
            "opened_at": now,
            "closed_at": None,
            "kind": kind,
            "drone_idx": drone_idx,
            "confidence": round(confidence, 1),
            "status": "ouvert",
            "source": source,
            "spectrum": list(spectrum) if spectrum else None,
            "timeline": [{"t": time.strftime("%H:%M:%S"), "event": f"Incident ouvert ({source})"}],
        }
        self.incidents.insert(0, incident)
        self.incidents = self.incidents[:300]
        self.incident_changed.emit(incident)
        return incident

    def close_incident(self, incident_id: int) -> Optional[dict]:
        for inc in self.incidents:
            if inc["id"] == incident_id and inc["status"] == "ouvert":
                inc["status"] = "clos"
                inc["closed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                inc["timeline"].append({"t": time.strftime("%H:%M:%S"), "event": "Incident cloture"})
                self.incident_changed.emit(inc)
                return inc
        return None

    def incident_report_html(self, incident_id: int) -> Optional[str]:
        """Rapport HTML exportable, genere a partir des donnees reelles de
        l'incident (aucune valeur inventee) -- port de la logique de
        generation de rapport du demonstrateur HTML original."""
        inc = next((i for i in self.incidents if i["id"] == incident_id), None)
        if inc is None:
            return None
        meta = ATTACK_META.get(inc["kind"], {"label": inc["kind"], "color": "#8291AC"})
        timeline_rows = "".join(
            f"<tr><td>{row['t']}</td><td>{row['event']}</td></tr>" for row in inc["timeline"])
        spectrum_note = ("Spectre RF synthetique capture au moment de la detection (voir donnees "
                          "jointes)." if inc["spectrum"] else "Aucune capture spectrale associee.")
        return f"""<!doctype html><html><head><meta charset="utf-8">
<title>Rapport d'incident #{inc['id']} -- Guardian Station / SISTA GCS</title>
<style>body{{font-family:Arial,sans-serif;background:#0A1220;color:#EAF0FA;padding:24px;}}
h1{{color:{meta['color']};}} table{{border-collapse:collapse;width:100%;margin-top:12px;}}
td,th{{border:1px solid #1B2740;padding:6px 10px;text-align:left;}}
.badge{{display:inline-block;padding:2px 10px;border-radius:12px;background:{meta['color']};color:#0A1220;font-weight:700;}}
</style></head><body>
<h1>Rapport d'incident #{inc['id']} -- {meta['label']}</h1>
<p><span class="badge">{inc['status'].upper()}</span></p>
<table>
<tr><th>Ouvert le</th><td>{inc['opened_at']}</td></tr>
<tr><th>Cloture le</th><td>{inc['closed_at'] or '--'}</td></tr>
<tr><th>Drone concerne</th><td>{'DR-00' + str(inc['drone_idx'] + 1) if inc['drone_idx'] >= 0 else 'Flotte entiere'}</td></tr>
<tr><th>Confiance de detection</th><td>{inc['confidence']}%</td></tr>
<tr><th>Source</th><td>{inc['source']}</td></tr>
</table>
<h2>Preuve spectrale</h2><p>{spectrum_note}</p>
<h2>Chronologie (horodatage a la seconde)</h2>
<table><tr><th>Heure</th><th>Evenement</th></tr>{timeline_rows}</table>
<p style="color:#8291AC;font-size:12px;margin-top:24px;">Genere par SISTA GCS / Guardian Station --
moteur de demonstration a regles (analyze_spectrum), aucun HackRF ni reseau de neurones entraine
implique dans cette detection.</p>
</body></html>"""

    # -- attaques manuelles ------------------------------------------------ #
    def trigger_attack(self, type_: str, intensity: int = 2, duration_s: Optional[float] = None,
                        target_idx: Optional[int] = None):
        duration_s = duration_s or (7 + intensity * 3)
        target_idx = target_idx if target_idx is not None else random.randrange(self.cfg.drone_count)
        self.active_attacks[type_] = {
            "target_idx": target_idx, "intensity": intensity,
            "end_time": time.time() + duration_s,
        }
        confidence = _clamp(50 + intensity * 15 + random.random() * 10, 0, 99)
        meta = ATTACK_META[type_]
        level = "red" if type_ in ("spoof", "ddos") else "yellow"
        self.push_alert(level, f"{meta['label']} declenche (simulation)",
                         f"Drone : DR-00{target_idx + 1}, Confiance : {confidence:.0f}%")
        self.hist_counts[type_] = self.hist_counts.get(type_, 0) + 1
        self.log_event("trigger", type_, {"intensity": intensity, "target_idx": target_idx})
        evidence = gen_spectrum(type_, intensity) if type_ in ("spoof", "jam") else None
        self._open_incident(type_, target_idx, confidence, spectrum=evidence, source="simulation manuelle")
        self.attack_state_changed.emit(self.active_attacks)

    def resolve_attack(self, type_: str, silent: bool = False):
        if type_ not in self.active_attacks:
            return
        del self.active_attacks[type_]
        if not silent:
            self.push_alert("green", f"{ATTACK_META[type_]['label']} resolu",
                             "Retour a la normale confirme par le moteur de detection.")
        self.log_event("resolve", type_, {})
        self.attack_state_changed.emit(self.active_attacks)

    def stop_all_attacks(self):
        for t in list(self.active_attacks.keys()):
            self.resolve_attack(t, silent=True)
        self.push_alert("green", "Toutes les attaques simulees arretees", "Systeme remis en etat nominal.")

    def _purge_expired(self):
        now = time.time()
        for t in [k for k, v in self.active_attacks.items() if v["end_time"] <= now]:
            self.resolve_attack(t)

    # -- arret d'urgence ----------------------------------------------- #
    def emergency_stop(self):
        if self.emergency_active:
            return
        self.emergency_active = True
        self.push_alert("red", "ARRET D'URGENCE ACTIVE",
                         f"Commande MAV_CMD_LAND envoyee a {self.cfg.drone_count} drone(s).")
        self.log_event("action", "emergency_stop", {})
        self._open_incident("emergency_stop", -1, 100.0, source="action operateur")

        def _land_complete():
            self.emergency_active = False
            self.push_alert("green", "Flotte atterrie en securite", "Prets pour redemarrage.")
        QTimer.singleShot(6000, _land_complete)

    # -- cycle principal -------------------------------------------------- #
    def _pick_auto_kind(self) -> str:
        r = random.random()
        if r < 0.85:
            return "normal"
        if r < 0.95:
            return "spoof"
        return "jam"

    def run_cycle(self):
        if self.emergency_active:
            return
        self._purge_expired()

        rf_spoof = self.active_attacks.get("spoof")
        rf_jam = self.active_attacks.get("jam")
        forced_target = None

        if rf_spoof and rf_jam:
            spectrum = combine_spectra(gen_spectrum("spoof", rf_spoof["intensity"]),
                                        gen_spectrum("jam", rf_jam["intensity"]))
            forced_target = rf_spoof["target_idx"]
        elif rf_spoof:
            spectrum = gen_spectrum("spoof", rf_spoof["intensity"])
            forced_target = rf_spoof["target_idx"]
        elif rf_jam:
            spectrum = gen_spectrum("jam", rf_jam["intensity"])
            forced_target = rf_jam["target_idx"]
        elif self.cfg.mode == "auto":
            self.cycle_t += 1
            kind = self._pick_auto_kind() if self.cycle_t % 6 == 0 else self.current_label
            if self.current_label != "normal" and random.random() < 0.5:
                kind = "normal"
            spectrum = gen_spectrum(kind)
        else:
            spectrum = gen_spectrum(self.cfg.mode)

        result = analyze_spectrum(spectrum)
        self.current_label = "multi" if (rf_spoof and rf_jam) else result.label

        alert_drone_idx = -1
        if self.current_label == "normal" and "injection" not in self.active_attacks and "ddos" not in self.active_attacks:
            if random.random() < 0.12:
                self.push_alert("green", "Systeme operationnel", "Tous les drones OK")
        elif self.current_label in ("multi", "spoof", "jam"):
            alert_drone_idx = forced_target if forced_target is not None else random.randrange(self.cfg.drone_count)
            if self.current_label == "spoof" and not rf_spoof and random.random() < 0.9:
                self.push_alert("red", "SPOOFING GPS detecte",
                                 f"Drone : DR-00{alert_drone_idx + 1}, Confiance : {result.confidence:.0f}%")
                self.hist_counts["spoof"] = self.hist_counts.get("spoof", 0) + 1
                self._open_incident("spoof", alert_drone_idx, result.confidence,
                                     spectrum=result.spectrum, source="detection automatique")
            elif self.current_label == "jam" and not rf_jam and random.random() < 0.9:
                self.push_alert("yellow", "Jamming detecte",
                                 f"Frequence 2,4 GHz, Confiance : {result.confidence:.0f}%")
                self.hist_counts["jam"] = self.hist_counts.get("jam", 0) + 1
                self._open_incident("jam", alert_drone_idx, result.confidence,
                                     spectrum=result.spectrum, source="detection automatique")

        risk = max(result.risk, 60 if "injection" in self.active_attacks else 0,
                   80 if "ddos" in self.active_attacks else 0)
        sig = self.cfg.base_signal - round((30 if rf_jam else 0) + result.risk / 6)

        self.session_log.append({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "kind": "tick",
                                  "label": self.current_label, "risk": result.risk,
                                  "confidence": result.confidence, "latency_ms": result.latency_ms})
        self.session_log = self.session_log[-1000:]

        self.tick.emit({
            "analysis": result, "label": self.current_label, "risk": risk,
            "alert_drone_idx": alert_drone_idx, "signal_dbm": sig,
            "active_attacks": dict(self.active_attacks),
        })

    def export_session_log(self) -> str:
        return json.dumps(self.session_log, indent=2, ensure_ascii=False)
