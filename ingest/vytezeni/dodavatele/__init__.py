"""
Parsery konkrétních dodavatelů pro PDF bez ISDOC. Klíč = IČO dodavatele.
Nový dodavatel: modul s parsuj(text) + funkce normalizuj(v) -> doklad, a záznam do PARSERY.
"""
from decimal import Decimal

from . import br, rittal


def _rittal(text):
    v = rittal.parsuj(text)
    return {
        "dodavatel": {"nazev": "Rittal s.r.o.", "ico": "26687356", "dic": "CZ26687356"},
        "cislo_dokladu": v.cislo_faktury, "variabilni_symbol": v.cislo_faktury,
        "datum_vystaveni": v.datum_vystaveni, "duzp": v.duzp, "datum_splatnosti": v.datum_splatnosti,
        "mena": "CZK", "platce_dph": True,
        "rozpis": v.rozpis_dph, "k_uhrade": v.konecna_castka,
        "reference": v.reference,
        "polozky": [{"artikl": p.artikl, "popis": p.popis, "mnozstvi": p.mnozstvi, "mj": p.mj,
                     "cena_mj": p.cena_mj_po_sleve, "zaklad": (p.celkem or 0) + p.recyklace}
                    for p in v.polozky],
    }, v.kontroly


def _br(text):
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


PARSERY = {
    "26687356": ("rittal", _rittal),
    "25328719": ("br", _br),
}


def najdi(text: str):
    """Podle IČO v textu PDF vrátí (název parseru, funkce) nebo None."""
    bez_mezer = text.replace(" ", "")
    for ico, p in PARSERY.items():
        if ico in bez_mezer:
            return p
    return None
