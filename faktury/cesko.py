"""
České pomůcky bez závislosti na Djangu: částky, IBAN, QR Platba (SPD), IČO.
"""
import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal

HALER = Decimal("0.01")


def zaokrouhli(c) -> Decimal:
    return Decimal(c).quantize(HALER, rounding=ROUND_HALF_UP)


def kc(castka, mena: str | None = None, desetinna=2) -> str:
    """Decimal('12345.6') → '12 345,60' (s nezlomitelnou mezerou)."""
    if castka is None or castka == "":
        return ""
    q = Decimal(castka).quantize(Decimal(1).scaleb(-desetinna), rounding=ROUND_HALF_UP)
    znamenko = "-" if q < 0 else ""
    cela, _, des = f"{abs(q):.{desetinna}f}".partition(".")
    skupiny = []
    while cela:
        skupiny.insert(0, cela[-3:])
        cela = cela[:-3]
    text = znamenko + " ".join(skupiny) + ("," + des if desetinna else "")
    return f"{text} {mena}" if mena else text


def mnozstvi(m) -> str:
    """Decimal('2.500') → '2,5'; Decimal('3.000') → '3'."""
    s = format(Decimal(m).normalize(), "f")
    return s.replace(".", ",")


# --- účty ---------------------------------------------------------------------------
RE_UCET = re.compile(r"^\s*(?:(\d{1,6})-)?(\d{2,10})\s*/\s*(\d{4})\s*$")
VAHY = [6, 3, 7, 9, 10, 5, 8, 4, 2, 1]


def ucet_platny(ucet: str) -> bool:
    m = RE_UCET.match(ucet or "")
    if not m:
        return False
    pred, cislo = (m[1] or "").zfill(10), m[2].zfill(10)
    ok = lambda s: sum(int(a) * b for a, b in zip(s, VAHY)) % 11 == 0
    return ok(pred) and ok(cislo)


def iban_z_uctu(ucet: str) -> str:
    """'123-4567890123/0100' → 'CZ..0100000123 4567890123'."""
    m = RE_UCET.match(ucet or "")
    if not m:
        return ""
    bban = m[3] + (m[1] or "").zfill(6) + m[2].zfill(10)
    kontrola = 98 - int(bban + "123500") % 97      # C=12, Z=35, 00
    return f"CZ{kontrola:02d}{bban}"


def iban_platny(iban: str) -> bool:
    iban = (iban or "").replace(" ", "").upper()
    if len(iban) < 15 or not iban[:2].isalpha():
        return False
    s = iban[4:] + iban[:4]
    return int("".join(str(int(c, 36)) for c in s)) % 97 == 1


def iban_formatovany(iban: str) -> str:
    iban = (iban or "").replace(" ", "")
    return " ".join(iban[i:i + 4] for i in range(0, len(iban), 4))


# --- QR Platba ------------------------------------------------------------------------
def _spd_text(s: str, delka: int) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[*]", " ", s).upper()[:delka]


def spd(iban: str, castka, vs: str = "", splatnost=None, zprava: str = "", ks: str = "") -> str:
    """Řetězec QR Platby (formát SPD 1.0, standard ČBA)."""
    casti = ["SPD", "1.0", f"ACC:{iban.replace(' ', '')}", f"AM:{zaokrouhli(castka):.2f}", "CC:CZK"]
    if splatnost:
        casti.append(f"DT:{splatnost:%Y%m%d}")
    if zprava:
        casti.append(f"MSG:{_spd_text(zprava, 60)}")
    if vs:
        casti.append(f"X-VS:{re.sub(r'[^0-9]', '', vs)[:10]}")
    if ks:
        casti.append(f"X-KS:{re.sub(r'[^0-9]', '', ks)[:10]}")
    return "*".join(casti)


# --- IČO --------------------------------------------------------------------------------
def ico_normalizuj(ico: str) -> str:
    ico = re.sub(r"\D", "", ico or "")
    return ico.zfill(8) if 0 < len(ico) <= 8 else ico


def ico_platne(ico: str) -> bool:
    ico = ico_normalizuj(ico)
    if not re.fullmatch(r"\d{8}", ico):
        return False
    s = sum(int(c) * w for c, w in zip(ico[:7], range(8, 1, -1)))
    return (11 - s % 11) % 10 == int(ico[7])
