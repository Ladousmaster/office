"""
Vytěžení dokumentů NÚKIB: Rozhodnutí o registraci, Osvědčení o digitálním úkonu.
Bez LLM – dokumenty mají pevnou strukturu.
Datum narození z osvědčení záměrně NEUKLÁDÁME (nepotřebujeme ho).
"""
import re
from datetime import date

from ingest.vytezeni.pdf import text as pdf_text

ROZHODNUTI = "rozhodnuti"
OSVEDCENI = "osvedceni"

_DATUM = r"(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})"
_CJ = r"(\d+/\d{4}-NÚKIB-[A-Z]+/[A-Z]+)"


def _d(m):
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None
    except ValueError:
        return None


def _najdi(vzor, t, flags=0):
    m = re.search(vzor, t, flags)
    return m.group(1).strip() if m else ""


def _jeden_radek(t):
    """Zalomení řádků mimo odstavce → mezera; rozdělená č. j. ("NÚKIB-\\nE/PN") spojit."""
    t = re.sub(r"NÚKIB-\s*\n\s*", "NÚKIB-", t)
    t = re.sub(r"NÚKIBE/", "NÚKIB-E/", t)   # varianta z některých extraktorů
    return re.sub(r"[ \t]*\n[ \t]*", " ", t)


def rozpoznej(text: str) -> str:
    hlava = text[:3000].upper()
    if "NÁRODNÍ ÚŘAD PRO KYBERNETICKOU" not in hlava:
        return ""
    if "ROZHODNUTÍ O REGISTRACI" in hlava:
        return ROZHODNUTI
    if "OSVĚDČENÍ O DIGITÁLNÍM ÚKONU" in hlava:
        return OSVEDCENI
    return ""


def vytez(data: bytes) -> dict:
    """Vrací {"druh": …, …údaje…} nebo {} když to není dokument NÚKIB."""
    t = pdf_text(data)
    druh = rozpoznej(t)
    if not druh:
        return {}
    r = _jeden_radek(t)
    hlava = r[:600]
    v = {
        "druh": druh,
        "datum": _d(re.search(r"Brno,\s*" + _DATUM, hlava)),
        "spisova_znacka": _najdi(r"Spisová značka:\s*(\S+)", r),
        "cj": _najdi(r"Číslo jednací:\s*" + _CJ, r),
    }
    if druh == ROZHODNUTI:
        ucastnik = re.search(
            r"účastník řízení\s+(.+?),\s*sídlem\s+(.+?),\s*IČO:\s*(\d{6,8})", r)
        sluzby = re.search(r"regulované služby ohlášené účastníkem řízení:\s*(.+?)\s*ODŮVODNĚNÍ", r, re.S)
        seznam = []
        if sluzby:
            for kus in re.split(r"(?=\b\d{1,2}\.\d{1,2}\s+[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ])", sluzby.group(1)):
                kus = kus.strip()
                if kus:
                    seznam.append(kus)
        v.update({
            "nazev": ucastnik.group(1).strip() if ucastnik else "",
            "sidlo": ucastnik.group(2).strip() if ucastnik else "",
            "ico": ucastnik.group(3) if ucastnik else "",
            "sluzby": seznam,
            "datum_ohlaseni": _d(re.search(r"přijal dne\s*" + _DATUM, r)),
            "cj_ohlaseni": _najdi(r"č\.\s*j\.\s*" + _CJ, r[r.find("ODŮVODNĚNÍ"):] if "ODŮVODNĚNÍ" in r else r),
            "rezim_z_textu": "vyssi" if re.search(r"režim(u|em)? vyšších povinností\s+(se\s+)?uplatn", r) else "",
        })
    else:
        v.update({
            "nazev": _najdi(r"Název organizace\s+(.+?)\s+IČO", r),
            "ico": _najdi(r"IČO\s+(\d{6,8})\s+Adresa sídla", r),
            "sidlo": _najdi(r"Adresa sídla\s+(.+?)\s+NÁRODNÍ ÚŘAD", r),
            "ukon": _najdi(r"Osoba činící úkon provedla\s+(.+?)\s+Přiložen", r),
            "datum_ukonu": _d(re.search(r"Datum a čas učinění úkonu\s*" + _DATUM, r)),
            "priloha": _najdi(r"Název přiloženého dokumentu\s+(\S+)", r),
        })
    return v


def json_safe(v: dict) -> dict:
    return {k: (x.isoformat() if isinstance(x, date) else x) for k, x in v.items()}
