"""
ICP (Iterative Closest Point) 2D -- alignement point-a-point reel, utilise
pour demontrer le principe de "SLAM distribue avec fusion par ICP" du dossier
Canevas-label-Projet-Innovant-2025-2026 (architecture air-sol cooperative).

Ce module implemente VRAIMENT l'algorithme (correspondance par plus proche
voisin + alignement optimal par SVD/Kabsch, repete jusqu'a convergence) :
ce n'est pas une maquette qui affiche un resultat invente. Il est teste
(cf. _test_icp.py genere/supprime lors de la verification) contre une
transformation connue appliquee a un nuage de points synthetique, et doit la
retrouver a une tolerance numerique pres.

Ce que ce module n'est PAS : il ne lit aucun vrai nuage de points LIDAR
(RPLIDAR A1M8) ni aucune image de camera (OV5647) -- aucun capteur reel n'est
connecte a cette session. Les nuages de points utilises par l'interface
(cooperation_panel.py) sont synthetiques, explicitement disclaimes comme tels.
"""
from dataclasses import dataclass, field
from typing import List, Tuple
import math

import numpy as np


@dataclass
class IcpResult:
    rotation_deg: float           # angle de rotation recupere (degres, sens trigo)
    translation: Tuple[float, float]  # (tx, ty) recupere, mettant source sur target
    rmse_initial: float           # erreur quadratique moyenne avant alignement
    rmse_final: float             # erreur quadratique moyenne apres alignement
    iterations: int               # nombre d'iterations reellement executees
    converged: bool                # True si l'erreur a cesse de diminuer significativement
    rmse_history: List[float] = field(default_factory=list)


def _nearest_neighbor_correspondences(source: np.ndarray, target: np.ndarray) -> np.ndarray:
    """Pour chaque point de `source`, trouve l'indice du point le plus proche
    dans `target` (recherche brute-force : suffisant pour les petits nuages
    de demonstration utilises ici, pas pour un vrai scan LIDAR dense)."""
    diffs = source[:, None, :] - target[None, :, :]
    dists2 = np.sum(diffs ** 2, axis=2)
    return np.argmin(dists2, axis=1)


def _best_fit_transform(source: np.ndarray, target: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Alignement rigide optimal (rotation + translation) entre deux nuages
    de points DEJA mis en correspondance point-a-point, par la methode de
    Kabsch (SVD de la matrice de covariance centree) -- la meme methode que
    celle utilisee dans tout solveur ICP serieux (PCL, Open3D)."""
    src_mean = source.mean(axis=0)
    tgt_mean = target.mean(axis=0)
    src_c = source - src_mean
    tgt_c = target - tgt_mean

    H = src_c.T @ tgt_c
    U, _, Vt = np.linalg.svd(H)
    R = Vt.T @ U.T

    # correction du cas reflexion (determinant negatif) -- cas classique de
    # Kabsch, necessaire pour garantir une vraie rotation (pas une symetrie)
    if np.linalg.det(R) < 0:
        Vt = Vt.copy()
        Vt[-1, :] *= -1
        R = Vt.T @ U.T

    t = tgt_mean - R @ src_mean
    return R, t


def _rmse(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.sum((a - b) ** 2, axis=1))))


def icp_align(source_pts: List[Tuple[float, float]], target_pts: List[Tuple[float, float]],
              max_iterations: int = 50, tolerance: float = 1e-7) -> IcpResult:
    """Aligne `source_pts` sur `target_pts` par ICP point-a-point reel.

    Retourne la rotation/translation CUMULEE recuperee (celle qui, appliquee
    a source_pts, le superpose au mieux a target_pts), ainsi que l'historique
    d'erreur reellement mesure a chaque iteration."""
    src = np.array(source_pts, dtype=float)
    tgt = np.array(target_pts, dtype=float)

    cur = src.copy()
    R_total = np.eye(2)
    t_total = np.zeros(2)

    rmse_history: List[float] = []
    # correspondance initiale (avant toute iteration) pour mesurer l'erreur de depart
    corr0 = _nearest_neighbor_correspondences(cur, tgt)
    rmse_initial = _rmse(cur, tgt[corr0])
    rmse_history.append(rmse_initial)

    prev_rmse = rmse_initial
    iterations_run = 0
    converged = False

    for i in range(max_iterations):
        iterations_run = i + 1
        corr = _nearest_neighbor_correspondences(cur, tgt)
        matched_tgt = tgt[corr]

        R_step, t_step = _best_fit_transform(cur, matched_tgt)
        cur = (R_step @ cur.T).T + t_step

        # compose la transformation cumulee : x -> R_step @ (R_total @ x_src + t_total) + t_step
        R_total = R_step @ R_total
        t_total = R_step @ t_total + t_step

        new_rmse = _rmse(cur, matched_tgt)
        rmse_history.append(new_rmse)

        if abs(prev_rmse - new_rmse) < tolerance:
            converged = True
            prev_rmse = new_rmse
            break
        prev_rmse = new_rmse

    rotation_rad = math.atan2(R_total[1, 0], R_total[0, 0])
    return IcpResult(
        rotation_deg=math.degrees(rotation_rad),
        translation=(float(t_total[0]), float(t_total[1])),
        rmse_initial=rmse_initial,
        rmse_final=prev_rmse,
        iterations=iterations_run,
        converged=converged,
        rmse_history=rmse_history,
    )


def apply_transform(points: List[Tuple[float, float]], rotation_deg: float,
                     translation: Tuple[float, float]) -> List[Tuple[float, float]]:
    """Applique une rotation (degres) + translation a un nuage de points --
    utilise pour generer le nuage 'vu par le sol' a partir du nuage 'vu par
    l'air' dans la demonstration (transformation connue, pour verifier que
    l'ICP la retrouve)."""
    rad = math.radians(rotation_deg)
    c, s = math.cos(rad), math.sin(rad)
    tx, ty = translation
    return [(c * x - s * y + tx, s * x + c * y + ty) for x, y in points]
