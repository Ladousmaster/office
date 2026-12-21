"""
Parsery konkrétních dodavatelů pro PDF bez ISDOC. Klíč = IČO dodavatele.
Nový dodavatel: modul s parsuj(text) + funkce normalizuj(v) -> doklad, a záznam do PARSERY.
"""
from decimal import Decimal

from . import abra, br, mrp, office, rittal, sonepar


def _s_recyklaci(polozky):
    """Recyklační poplatek jako samostatná položka hned za zbožím (ať v ABŘE sedí množství × cena)."""
    out = []
    for p in polozky:
        rec = p.pop("_recyklace", 0) or 0
        out.append(p)
        if rec:
            out.append({"artikl": "", "popis": f"Recyklační poplatek {p['artikl']}".strip(), "mnozstvi": Decimal(1),
                        "mj": "", "cena_mj": rec, "zaklad": rec, **({"sazba": p["sazba"]} if "sazba" in p else {})})
    return out


def _rittal(text, **kw):
    v = rittal.parsuj(text)
    return {
        "dodavatel": {"nazev": "Rittal s.r.o.", "ico": "26687356", "dic": "CZ26687356"},
        "cislo_dokladu": v.cislo_faktury, "variabilni_symbol": v.cislo_faktury,
        "datum_vystaveni": v.datum_vystaveni, "duzp": v.duzp, "datum_splatnosti": v.datum_splatnosti,
        "mena": "CZK", "platce_dph": True,
        "rozpis": v.rozpis_dph, "k_uhrade": v.konecna_castka,
        "reference": v.reference,
        "polozky": _s_recyklaci([{"artikl": p.artikl, "popis": p.popis, "mnozstvi": p.mnozstvi, "mj": p.mj,
                                  "cena_mj": p.cena_mj_po_sleve, "zaklad": p.celkem or 0, "_recyklace": p.recyklace}
                                 for p in v.polozky]) + ([{"artikl": "", "popis": "Dopravné", "mnozstvi": Decimal(1), "mj": "",
                                             "cena_mj": v.doprava, "zaklad": v.doprava}] if v.doprava else []),
    }, v.kontroly


def _br(text, **kw):
    v = br.parsuj(text)
    ref = "; ".join(f"{k.replace('Referencni cislo ', 'ref. ')}: {h}" for k, h in v.reference.items() if h)
    return {
        "dodavatel": {"nazev": "B+R automatizace, spol. s r.o.", "ico": "25328719", "dic": "CZ25328719"},
        "cislo_dokladu": v.cislo_faktury, "variabilni_symbol": v.cislo_faktury,
        "datum_vystaveni": v.datum_vystaveni, "duzp": v.duzp, "datum_splatnosti": v.datum_splatnosti,
        "mena": v.mena, "platce_dph": True,
        "rozpis": v.rozpis_dph, "k_uhrade": v.celkem,
        "cislo_uctu": v.cislo_uctu, "iban": v.iban,
        "reference": " · ".join(x for x in (v.objednavka and f"obj. {v.objednavka}", ref) if x),
        "polozky": [{"artikl": p.material, "popis": p.popis, "mnozstvi": p.mnozstvi, "mj": p.mj,
                     "cena_mj": p.cena_mj, "zaklad": p.celkem} for p in v.pozice],
    }, v.kontroly


def _sonepar(text, **kw):
    v = sonepar.parsuj(text)
    return {
        "dodavatel": {"nazev": "Sonepar Česká republika spol. s r.o.", "ico": "47450436", "dic": "CZ47450436"},
        "cislo_dokladu": v.cislo, "variabilni_symbol": v.cislo,
        "datum_vystaveni": v.datum_vystaveni, "duzp": v.duzp, "datum_splatnosti": v.datum_splatnosti,
        "mena": "CZK", "platce_dph": True,
        "rozpis": v.rozpis, "k_uhrade": v.celkem,
        "cislo_uctu": v.cislo_uctu, "iban": v.iban,
        "reference": ", ".join(v.objednavky),
        "polozky": _s_recyklaci([{"artikl": p.artikl, "popis": " ".join([p.nazev] + p.popis),
                                  "mnozstvi": p.mnozstvi, "mj": p.mj, "cena_mj": p.cena_mj, "zaklad": p.celkem,
                                  "sazba": p.sazba, "_recyklace": p.recyklace} for p in v.polozky]),
    }, v.kontroly


# parser pro konkrétního dodavatele (podle IČO v textu): (název, funkce, potřebuje text s rozložením)
PARSERY = {
    "26687356": ("rittal", _rittal, False),
    "25328719": ("br", _br, False),
    "47450436": ("sonepar", _sonepar, False),
}

# parser podle šablony (podle značky v textu) – pro všechny dodavatele, kteří fakturují z daného systému
class _Nase:
    """Značka pro faktury z office.rudolf.cz – kombinace prvků šablony, ne jeden text."""
    @staticmethod
    def search(text):
        return office.je_nase(text)


SABLONY = [
    (abra.ZNACKA, "ABRA", abra.parsuj, True),
    (_Nase, "office", office.parsuj, True),
    (mrp.ZNACKA, "MRP", mrp.parsuj, False),
]


def najdi(text: str):
    """Vrátí (název, funkce, layout) – nejdřív podle IČO dodavatele, pak podle šablony. Jinak None."""
    bez_mezer = text.replace(" ", "")
    for ico, p in PARSERY.items():
        if ico in bez_mezer:
            return p
    for znacka, jmeno, fn, layout in SABLONY:
        if znacka.search(text):
            return jmeno, fn, layout
    return None
