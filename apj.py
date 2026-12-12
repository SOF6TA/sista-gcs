"""
Parseur et validateur du format .apj (firmware PX4), d'apres la structure
reelle utilisee par l'outil officiel px_uploader.py (verifiee le
2026-12-11 contre le code source :
https://raw.githubusercontent.com/ArduPilot/PX4Firmware/master/Tools/px_uploader.py) :
un fichier JSON avec au moins les champs "image" (binaire du firmware,
compresse zlib puis encode en base64), "image_size" (taille attendue APRES
decompression), "board_id" et "board_revision".

Ce que ce module verifie REELLEMENT (sans materiel connecte) :
  - le fichier est un JSON valide et contient les champs obligatoires ;
  - le champ "image" se decode (base64) et se decompresse (zlib) sans
    erreur ;
  - la taille decompressee correspond exactement a "image_size" declare.

Ce que ce module NE verifie PAS (honnete, pas invente) : le CRC materiel
calcule par le bootloader du Pixhawk (commande GET_CRC du protocole serie)
utilise une table de lookup CRC-32 specifique au firmware du bootloader
qui n'a pas ete retrouvee/verifiee dans cette session -- recalculer un CRC
et affirmer qu'il correspond a celui du bootloader serait fabriquer une
verification qui n'a pas eu lieu. La seule verification d'integrite
materielle fiable reste la commande GET_CRC reelle executee sur un
vrai Pixhawk (app/firmware/px4_bootloader.py), qui n'est exercee ici que si
un bootloader repond reellement sur le port serie choisi.
"""
import base64
import json
import zlib
from dataclasses import dataclass
from typing import List


class ApjError(ValueError):
    pass


@dataclass
class ApjFirmware:
    board_id: int
    board_revision: int
    image_size_declared: int
    image: bytes               # firmware binaire decompresse
    raw_fields: dict


REQUIRED_FIELDS = ["image", "image_size", "board_id"]


def parse_apj(path: str) -> ApjFirmware:
    with open(path, "r", encoding="utf-8") as f:
        try:
            desc = json.load(f)
        except json.JSONDecodeError as e:
            raise ApjError(f"JSON invalide : {e}")

    missing = [f for f in REQUIRED_FIELDS if f not in desc]
    if missing:
        raise ApjError(f"champ(s) obligatoire(s) manquant(s) : {', '.join(missing)}")

    try:
        compressed = base64.b64decode(desc["image"])
    except Exception as e:
        raise ApjError(f"champ 'image' : decodage base64 impossible ({e})")

    try:
        image = zlib.decompress(compressed)
    except zlib.error as e:
        raise ApjError(f"champ 'image' : decompression zlib impossible ({e})")

    declared_size = int(desc["image_size"])
    if len(image) != declared_size:
        raise ApjError(f"taille incoherente : image_size declare={declared_size} octets, "
                        f"image decompressee reelle={len(image)} octets")

    return ApjFirmware(
        board_id=int(desc["board_id"]),
        board_revision=int(desc.get("board_revision", -1)),
        image_size_declared=declared_size,
        image=image,
        raw_fields={k: v for k, v in desc.items() if k != "image"},
    )


def validate_apj_for_board(fw: ApjFirmware, expected_board_id: int = None) -> List[str]:
    """Verifications supplementaires non bloquantes (avertissements) : pas
    d'acces materiel ici, juste de la coherence de descripteur."""
    warnings = []
    if expected_board_id is not None and fw.board_id != expected_board_id:
        warnings.append(
            f"board_id du fichier ({fw.board_id}) != board_id attendu ({expected_board_id}) -- "
            f"ce firmware n'est probablement PAS destine a cette carte")
    if fw.image_size_declared == 0:
        warnings.append("image vide (0 octet) -- fichier .apj suspect")
    return warnings
