"""
Parser faktur Rittal s.r.o. (IČO 26687356) – položky podle pevného layoutu, bez LLM.


Struktura položky na faktuře:
  1 8660003 6 BAL 1.370,00 CZK 8.220,00          ← pozice, artikl, množství, MJ, cena/MJ, netto
  Podstavec VX šxv 800x100mm, RAL9005            ← popis (1–2 řádky)
  EAN 4028177978058
  TARIC: 94039910
  Základní sleva (%) -23,00 % -1.890,60          ← volitelně
  Cena pol. celkem 1.054,90 CZK 6.329,40         ← volitelně (cena po slevě)
  Recyklační příspěvek 1,68 CZK 5,04             ← volitelně (samostatně, vlastní řádek DPH)
"""
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from decimal import Decimal


CISLO = r"-?[\d.]+,\d{2}"


def num(s: str) -> Decimal:
    """'1.370,00' → Decimal('1370.00')"""
    return Decimal(s.replace(".", "").replace(",", "."))


RE_POLOZKA = re.compile(
    rf"^(?P<pozice>\d+) (?P<artikl>\S+) (?P<mnozstvi>[\d.,]+) (?P<mj>[A-ZÁ-Ž]+) "
    rf"(?P<cena>{CISLO}) CZK (?P<netto>{CISLO})$"
)
RE_SLEVA = re.compile(rf"^Základní sleva \(%\) (?P<pct>{CISLO}) % (?P<castka>{CISLO})$")
RE_PO_SLEVE = re.compile(rf"^Cena pol\. celkem (?P<cena>{CISLO}) CZK (?P<celkem>{CISLO})$")
RE_RECYKLACE = re.compile(rf"^Recyklační příspěvek (?P<cena>{CISLO}) CZK (?P<celkem>{CISLO})$")
RE_KONEC_POPISU = re.compile(r"^(EAN |TARIC:|Základní sleva|Cena pol\.|Recyklační|Rittal s\.r\.o\.)")

RE_FAKTURA = re.compile(r"^(?P<cislo>\d{10}) / (?P<datum>\d\d\.\d\d\.\d{4})")
RE_REFERENCE = re.compile(
    r"^Firma (?P<ref>.+?) / (?P<ref_datum>\d\d\.\d\d\.\d{4}) (?P<duzp>\d\d\.\d\d\.\d{4})$"
)
RE_SOUHRN = {
    "soucet_netto": re.compile(rf"^Součet pozic netto ({CISLO})$"),
    "soucet_recyklace": re.compile(rf"^Součet pozic Rec\.př\. ({CISLO})$"),
    "doprava": re.compile(rf"^Dopravné celkem ({CISLO})$"),
    "konecna_castka": re.compile(rf"^Konečná částka CZK ({CISLO})$"),
}
RE_DPH = re.compile(rf"^DPH z (?P<zaklad>{CISLO}) (?P<sazba>[\d,]+) % (?P<dph>{CISLO})$")
RE_SPLATNOST = re.compile(r"^Datum splatnosti (\d\d\.\d\d\.\d{4})$")


@dataclass
class Polozka:
    pozice: int
    artikl: str
    popis: str
    mnozstvi: Decimal
    mj: str
    cena_mj: Decimal
    netto: Decimal
    sleva_pct: Decimal = Decimal("0")
    sleva: Decimal = Decimal("0")
    cena_mj_po_sleve: Decimal | None = None
    celkem: Decimal | None = None          # cena po slevě (bez recyklace)
    recyklace: Decimal = Decimal("0")


@dataclass
class Vysledek:
    cislo_faktury: str = ""
    datum_vystaveni: str = ""
    duzp: str = ""
    datum_splatnosti: str = ""
    reference: str = ""                    # Rittal "Referenční" = číslo zakázky z objednávky
    polozky: list = field(default_factory=list)
    rozpis_dph: list = field(default_factory=list)
    soucet_netto: Decimal | None = None
    soucet_recyklace: Decimal | None = None
    doprava: Decimal = Decimal("0")        # "Dopravné celkem" – v součtu pozic netto, ne v položkách
    konecna_castka: Decimal | None = None
    kontroly: list = field(default_factory=list)


def iso(d: str) -> str:
    dd, mm, rrrr = d.split(".")
    return f"{rrrr}-{mm}-{dd}"


def parsuj(text: str) -> Vysledek:
    v = Vysledek()
    radky = [r.strip() for r in text.splitlines()]
    aktualni: Polozka | None = None
    popis: list[str] = []
    popis_hotovy = False

    def uzavri():
        nonlocal aktualni, popis, popis_hotovy
        if aktualni:
            aktualni.popis = " ".join(popis).lstrip("$*").strip()
            if aktualni.celkem is None:             # bez slevy
                aktualni.celkem = aktualni.netto
                aktualni.cena_mj_po_sleve = aktualni.cena_mj
            v.polozky.append(aktualni)
        aktualni, popis, popis_hotovy = None, [], False

    for i, r in enumerate(radky):
        # --- hlavička ---
        if not v.cislo_faktury and (m := RE_FAKTURA.match(r)):
            v.cislo_faktury, v.datum_vystaveni = m["cislo"], iso(m["datum"])
        if not v.reference and (m := RE_REFERENCE.match(r)):
            v.reference, v.duzp = m["ref"].strip(), iso(m["duzp"])
        if m := RE_SPLATNOST.match(r):
            v.datum_splatnosti = iso(m[1])

        # --- položky ---
        if m := RE_POLOZKA.match(r):
            uzavri()
            aktualni = Polozka(
                pozice=int(m["pozice"]), artikl=m["artikl"], popis="",
                mnozstvi=num(m["mnozstvi"]) if "," in m["mnozstvi"] else Decimal(m["mnozstvi"]),
                mj=m["mj"], cena_mj=num(m["cena"]), netto=num(m["netto"]),
            )
            continue
        if aktualni:
            if m := RE_SLEVA.match(r):
                aktualni.sleva_pct, aktualni.sleva = abs(num(m["pct"])), abs(num(m["castka"]))
                continue
            if m := RE_PO_SLEVE.match(r):
                aktualni.cena_mj_po_sleve, aktualni.celkem = num(m["cena"]), num(m["celkem"])
                continue
            if m := RE_RECYKLACE.match(r):
                aktualni.recyklace = num(m["celkem"])
                continue
            if r.startswith("EAN "):
                popis_hotovy = True
                continue
            if not popis_hotovy and not RE_KONEC_POPISU.match(r):
                popis.append(r)
                continue

        # --- souhrn ---
        for klic, rx in RE_SOUHRN.items():
            if m := rx.match(r):
                uzavri()
                setattr(v, klic, num(m[1]))
        if m := RE_DPH.match(r):
            v.rozpis_dph.append({
                "sazba": num(m["sazba"] + ",00") if "," not in m["sazba"] else Decimal(m["sazba"].replace(",", ".")),
                "zaklad": num(m["zaklad"]), "dph": num(m["dph"]),
            })
    uzavri()
    zkontroluj(v)
    return v


def zkontroluj(v: Vysledek):
    k = v.kontroly
    soucet = sum(p.celkem for p in v.polozky)
    recykl = sum(p.recyklace for p in v.polozky)
    dph_celkem = sum(x["zaklad"] + x["dph"] for x in v.rozpis_dph)

    def ok(nazev, a, b):
        k.append(("✔" if a == b else "✗") + f" {nazev}: {a} {'=' if a == b else '≠'} {b}")

    for p in v.polozky:
        if p.netto - p.sleva != p.celkem:
            k.append(f"✗ pozice {p.pozice}: {p.netto} − {p.sleva} ≠ {p.celkem}")
    if v.soucet_netto is not None and v.soucet_recyklace is not None:
        # Součet pozic netto = položky po slevě + dopravné + recyklační příspěvky
        ok("položky po slevě + dopravné", soucet + v.doprava, v.soucet_netto - v.soucet_recyklace)
        ok("recyklační příspěvky", recykl, v.soucet_recyklace)
    if v.soucet_netto is not None and v.rozpis_dph:
        ok("součet pozic netto = základ DPH", v.soucet_netto, sum(x["zaklad"] for x in v.rozpis_dph))
    if v.konecna_castka is not None:
        ok("rozpis DPH = konečná částka", dph_celkem, v.konecna_castka)
    if not v.polozky:
        k.append("✗ nenalezena žádná položka – změnil se layout?")
