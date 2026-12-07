"""Načtení subjektu z ARES (REST API Ministerstva financí) podle IČO."""
import logging

import requests

from .cesko import ico_normalizuj, ico_platne

log = logging.getLogger(__name__)
URL = "https://ares.gov.cz/ekonomicke-subjekty-v-be/rest/ekonomicke-subjekty/{ico}"
SOUDY = {"MSPH": "Městského soudu v Praze", "KSBR": "Krajského soudu v Brně",
         "KSHK": "Krajského soudu v Hradci Králové", "KSOS": "Krajského soudu v Ostravě",
         "KSPL": "Krajského soudu v Plzni", "KSUL": "Krajského soudu v Ústí nad Labem",
         "KSCB": "Krajského soudu v Českých Budějovicích"}


class AresChyba(Exception):
    pass


def _ulice(s: dict) -> str:
    cislo = str(s.get("cisloDomovni") or "")
    if s.get("cisloOrientacni"):
        cislo += f"/{s['cisloOrientacni']}{s.get('cisloOrientacniPismeno', '')}"
    nazev = s.get("nazevUlice") or s.get("nazevCastiObce") or s.get("nazevObce") or ""
    return f"{nazev} {cislo}".strip()


def _psc(psc) -> str:
    p = str(psc or "")
    return f"{p[:3]} {p[3:]}" if len(p) == 5 else p


def _zapis(data: dict) -> str:
    for d in data.get("dalsiUdaje", []):
        sz = d.get("spisovaZnacka")
        if sz and "/" in sz:
            oddil, soud = sz.split("/", 1)
            return f"{oddil} vedená u {SOUDY.get(soud, soud)}"
    return ""


def nacti(ico: str) -> dict:
    ico = ico_normalizuj(ico)
    if not ico_platne(ico):
        raise AresChyba("Neplatné IČO.")
    try:
        r = requests.get(URL.format(ico=ico), timeout=10, headers={"Accept": "application/json"})
    except requests.RequestException as e:
        log.warning("ARES nedostupný: %s", e)
        raise AresChyba("ARES je nedostupný, zkuste to později.") from e
    if r.status_code == 404:
        raise AresChyba("Subjekt s tímto IČO v ARES není.")
    if not r.ok:
        raise AresChyba(f"ARES vrátil chybu {r.status_code}.")
    d = r.json()
    s = d.get("sidlo") or {}
    return {
        "ico": d.get("ico", ico),
        "nazev": d.get("obchodniJmeno", ""),
        "dic": d.get("dic", ""),
        "ulice": _ulice(s),
        "mesto": s.get("nazevObce", ""),
        "psc": _psc(s.get("psc")),
        "zeme": s.get("nazevStatu") or "Česká republika",
        "platce_dph": (d.get("seznamRegistraci") or {}).get("stavZdrojeDph") == "AKTIVNI",
        "zapis": _zapis(d),
    }
