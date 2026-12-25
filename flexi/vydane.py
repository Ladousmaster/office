"""
Vydané faktury z ABRA Flexi (evidence faktura-vydana) – jen čtení, pro přehled v office.
Data se nekopírují do databáze: načtou se z ABRY a na pár minut se drží v cache.
"""
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

from django.core.cache import cache

from .client import FlexiClient

EVIDENCE = "faktura-vydana"
POLE = ("id,kod,typDokl,firma,nazFirmy,ic,datVyst,datSplat,duzpPuv,varSym,cisObj,popis,zakazka,"
        "sumZklCelkem,sumDphCelkem,sumCelkem,mena,sumCelkemMen,zbyvaUhradit,zbyvaUhraditMen,"
        "stavUhrK,datUhr,storno")
CACHE_S = 300
UHRAZENO = ("stavUhr.uhrazeno", "stavUhr.uhrazenoRucne")
CASTECNE = ("stavUhr.castUhr", "stavUhr.castUhrRucne")


def _d(s) -> date | None:
    try:
        return date.fromisoformat(str(s)[:10]) if s else None
    except ValueError:
        return None


def _n(s) -> Decimal:
    try:
        return Decimal(str(s)) if s not in (None, "") else Decimal(0)
    except InvalidOperation:
        return Decimal(0)


def _kod(s) -> str:
    return str(s or "").split(" ")[0].removeprefix("code:")


def normalizuj(z: dict, dnes: date) -> dict:
    mena = _kod(z.get("mena")) or "CZK"
    stav_k = z.get("stavUhrK") or ""
    storno = str(z.get("storno", "")).lower() == "true"
    zbyva = _n(z.get("zbyvaUhraditMen") if mena != "CZK" else z.get("zbyvaUhradit"))
    splatnost = _d(z.get("datSplat"))
    if storno:
        stav = "storno"
    elif stav_k in UHRAZENO:
        stav = "uhrazena"
    elif splatnost and splatnost < dnes:
        stav = "po_splatnosti"
    elif stav_k in CASTECNE:
        stav = "castecne"
    else:
        stav = "neuhrazena"
    return {
        "id": str(z.get("id", "")), "cislo": z.get("kod", ""), "typ": _kod(z.get("typDokl")),
        "odberatel": z.get("nazFirmy") or _kod(z.get("firma")), "odberatel_kod": _kod(z.get("firma")),
        "ico": z.get("ic", ""), "vystaveno": _d(z.get("datVyst")), "splatnost": splatnost,
        "duzp": _d(z.get("duzpPuv")), "uhrazeno": _d(z.get("datUhr")), "vs": z.get("varSym", ""),
        "objednavka": z.get("cisObj", ""), "popis": z.get("popis", ""), "zakazka": _kod(z.get("zakazka")),
        "bez_dph": _n(z.get("sumZklCelkem")), "dph": _n(z.get("sumDphCelkem")), "celkem": _n(z.get("sumCelkem")),
        "mena": mena, "celkem_men": _n(z.get("sumCelkemMen")), "zbyva": zbyva,
        "zbyva_kc": zbyva if mena == "CZK" else (zbyva * _n(z.get("sumCelkem")) / _n(z.get("sumCelkemMen"))
                                                 if _n(z.get("sumCelkemMen")) else Decimal(0)).quantize(Decimal("0.01")),
        "stav": stav, "castecne": stav_k in CASTECNE,
        "dni_po_splatnosti": (dnes - splatnost).days if stav == "po_splatnosti" else 0,
    }


def nacti(firma, od: date, do: date, obnovit=False) -> list[dict]:
    """Vydané faktury firmy s datem vystavení od–do (včetně), nejnovější první."""
    klic = f"flexi-vydane:{firma.flexi_kod}:{od}:{do}"
    data = None if obnovit else cache.get(klic)
    if data is None:
        c = FlexiClient(firma.flexi_kod)
        filtr = quote(f"datVyst >= '{od.isoformat()}' and datVyst <= '{do.isoformat()}'", safe="")
        data, start = [], 0
        while True:                                   # stránkování po 500
            davka = c.evidence(f"{EVIDENCE}/({filtr})", detail=f"custom:{POLE}", limit=500, start=start,
                               order="datVyst@D")
            data += davka
            if len(davka) < 500 or start > 10000:
                break
            start += 500
        cache.set(klic, data, CACHE_S)
    dnes = date.today()
    return [normalizuj(z, dnes) for z in data]


def pdf(firma, flexi_id: str) -> bytes:
    if not str(flexi_id).isdigit():
        raise ValueError("Neplatné id dokladu.")
    return FlexiClient(firma.flexi_kod).stahni(f"{EVIDENCE}/{flexi_id}.pdf")


def souhrny(faktury: list[dict]) -> dict:
    """Součty (jen v Kč, bez storen) celkem, po měsících a po odběratelích."""
    platne = [f for f in faktury if f["stav"] != "storno"]
    mesice, odberatele = {}, {}
    for f in platne:
        m = f["vystaveno"].replace(day=1) if f["vystaveno"] else None
        x = mesice.setdefault(m, {"mesic": m, "pocet": 0, "bez_dph": Decimal(0), "celkem": Decimal(0)})
        x["pocet"] += 1; x["bez_dph"] += f["bez_dph"]; x["celkem"] += f["celkem"]
        o = odberatele.setdefault(f["odberatel"], {"odberatel": f["odberatel"], "pocet": 0,
                                                   "bez_dph": Decimal(0), "neuhrazeno": Decimal(0)})
        o["pocet"] += 1; o["bez_dph"] += f["bez_dph"]
        if f["stav"] in ("neuhrazena", "po_splatnosti", "castecne"):
            o["neuhrazeno"] += f["zbyva_kc"]
    neuhr = [f for f in platne if f["stav"] in ("neuhrazena", "po_splatnosti", "castecne")]
    po = [f for f in platne if f["stav"] == "po_splatnosti"]
    return {
        "pocet": len(platne),
        "bez_dph": sum((f["bez_dph"] for f in platne), Decimal(0)),
        "celkem": sum((f["celkem"] for f in platne), Decimal(0)),
        "neuhrazeno": sum((odb["neuhrazeno"] for odb in odberatele.values()), Decimal(0)),
        "pocet_neuhrazenych": len(neuhr),
        "po_splatnosti": sum((f["zbyva_kc"] for f in po), Decimal(0)),
        "pocet_po_splatnosti": len(po),
        "mesice": sorted(mesice.values(), key=lambda x: x["mesic"] or date.min, reverse=True),
        "odberatele": sorted(odberatele.values(), key=lambda x: x["bez_dph"], reverse=True),
    }
