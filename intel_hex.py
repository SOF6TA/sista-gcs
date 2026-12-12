"""
Parseur et validateur REEL du format Intel HEX (.hex), utilise pour les
firmwares Arduino/AVR flashes par STK500. Format standard (pas invente ici) :
chaque ligne ":LLAAAATT[DD...]CC" en ASCII hexadecimal --
  LL = nombre d'octets de donnees
  AAAA = adresse 16 bits
  TT = type d'enregistrement (00 donnees, 01 fin de fichier, 02/04 adresse
       etendue, 03/05 adresse de depart)
  DD... = donnees (LL octets)
  CC = checksum : complement a deux de la somme (modulo 256) de tous les
       octets LL+AAAA(2)+TT+DD...

La validation du checksum est de l'arithmetique pure, verifiable
independamment (pas besoin de source externe) -- testee avec un fichier
valide ET un fichier corrompu pour prouver que les deux cas sont bien
detectes.
"""
from dataclasses import dataclass
from typing import List, Tuple


class IntelHexError(ValueError):
    pass


@dataclass
class HexRecord:
    line_no: int
    record_type: int
    address: int          # adresse absolue 32 bits (tient compte de 02/04)
    data: bytes


def _checksum_ok(bytes_no_checksum: List[int], checksum: int) -> bool:
    total = sum(bytes_no_checksum) & 0xFF
    return ((0x100 - total) & 0xFF) == checksum


def parse_intel_hex(path: str) -> Tuple[List[HexRecord], int]:
    """Parse un fichier Intel HEX. Retourne (liste des enregistrements de
    donnees avec adresse absolue resolue, taille totale en octets de
    donnees). Leve IntelHexError avec le numero de ligne exact si un
    checksum est invalide ou si la syntaxe est malformee -- ne tente JAMAIS
    de "deviner" un fichier corrompu comme valide."""
    records: List[HexRecord] = []
    ext_linear_addr = 0
    ext_segment_addr = 0
    total_data_bytes = 0
    saw_eof = False

    with open(path, "r", encoding="ascii", errors="strict") as f:
        for line_no, raw in enumerate(f, start=1):
            line = raw.strip()
            if not line:
                continue
            if not line.startswith(":"):
                raise IntelHexError(f"ligne {line_no} : ne commence pas par ':'")
            body = line[1:]
            if len(body) < 10 or len(body) % 2 != 0:
                raise IntelHexError(f"ligne {line_no} : longueur hexadecimale invalide")
            try:
                raw_bytes = bytes.fromhex(body)
            except ValueError:
                raise IntelHexError(f"ligne {line_no} : caracteres hexadecimaux invalides")

            byte_count = raw_bytes[0]
            addr16 = (raw_bytes[1] << 8) | raw_bytes[2]
            rtype = raw_bytes[3]
            data = raw_bytes[4:4 + byte_count]
            if len(data) != byte_count:
                raise IntelHexError(f"ligne {line_no} : nombre d'octets de donnees incoherent "
                                     f"(attendu {byte_count}, trouve {len(data)})")
            checksum = raw_bytes[4 + byte_count]
            if len(raw_bytes) != 4 + byte_count + 1:
                raise IntelHexError(f"ligne {line_no} : longueur totale incoherente")

            if not _checksum_ok(list(raw_bytes[:4 + byte_count]), checksum):
                raise IntelHexError(f"ligne {line_no} : checksum invalide")

            if rtype == 0x00:  # donnees
                abs_addr = ext_linear_addr + ext_segment_addr + addr16
                records.append(HexRecord(line_no=line_no, record_type=rtype,
                                          address=abs_addr, data=data))
                total_data_bytes += byte_count
            elif rtype == 0x01:  # fin de fichier
                saw_eof = True
                break
            elif rtype == 0x02:  # adresse de segment etendue (x16)
                if byte_count != 2:
                    raise IntelHexError(f"ligne {line_no} : enregistrement 02 malforme")
                ext_segment_addr = ((data[0] << 8) | data[1]) << 4
                ext_linear_addr = 0
            elif rtype == 0x04:  # adresse lineaire etendue (x16 bits hauts)
                if byte_count != 2:
                    raise IntelHexError(f"ligne {line_no} : enregistrement 04 malforme")
                ext_linear_addr = ((data[0] << 8) | data[1]) << 16
                ext_segment_addr = 0
            elif rtype in (0x03, 0x05):  # adresse de depart -- ignoree pour le flashage
                pass
            else:
                raise IntelHexError(f"ligne {line_no} : type d'enregistrement inconnu 0x{rtype:02x}")

    if not saw_eof:
        raise IntelHexError("fichier incomplet : aucun enregistrement de fin (type 01) trouve")

    return records, total_data_bytes


def flatten_image(records: List[HexRecord]) -> Tuple[int, bytes]:
    """Reconstruit une image binaire continue a partir des enregistrements
    (en supposant qu'ils forment une plage contigue, ce qui est le cas
    normal pour un firmware AVR simple) -- renvoie (adresse_de_depart, data).
    Les trous entre enregistrements non contigus sont combles par 0xFF
    (convention flash AVR vierge), pas silencieusement ignores."""
    if not records:
        return 0, b""
    ordered = sorted(records, key=lambda r: r.address)
    start = ordered[0].address
    end = ordered[-1].address + len(ordered[-1].data)
    buf = bytearray([0xFF] * (end - start))
    for r in ordered:
        offset = r.address - start
        buf[offset:offset + len(r.data)] = r.data
    return start, bytes(buf)
