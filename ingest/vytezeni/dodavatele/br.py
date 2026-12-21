"""
Parser faktur B+R automatizace, spol. s r.o. (IČO 25328719) – výstup ze SAP
(formulář ZRVINVOICE01). Bez diakritiky, dvouúrovňové pozice (servis + opravované zařízení).

"""
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from decimal import Decimal


CISLO = r"[\d.]+,\d{2}"
DATUM = r"\d\d\.\d\d\.\d{4}"


def num(s: str) -> Decimal:
    return Decimal(s.replace(".", "").replace(",", "."))


def iso(d: str) -> str:
    dd, mm, rrrr = d.split(".")
    return f"{rrrr}-{mm}-{dd}"


RE_CISLO_DATUM = re.compile(rf"(\d{{10}}) / ({DATUM}) /\s*$")
RE_KONCI_DATEM = re.compile(rf"({DATUM})$")
RE_OBJEDNAVKA = re.compile(rf"^(\S+) / ({DATUM}) / (\S+)$")
RE_SPLATNOST = re.compile(rf"Splatno do ({DATUM})")
RE_POZICE = re.compile(r"^(?P<poz>\d{6}) (?P<mat>\S+) (?P<mn>[\d.,]+) (?P<mj>\S+) \(\S+\)$")
RE_CENA = re.compile(rf"^(?P<cena>{CISLO}) (?P<mena>CZK|EUR) (?P<za>[\d.,]+) (?P<mj>\S+) (?P<celkem>{CISLO})$")
RE_ZAKLAD = re.compile(rf"^Zaklad DPH ({CISLO})$")
RE_DPH = re.compile(rf"^DPH (?P<sazba>[\d,]+) % (?P<zaklad>{CISLO}) (?P<dph>{CISLO})$")
RE_CELKEM = re.compile(rf"^Cena celkem (?P<mena>CZK|EUR) (?P<celkem>{CISLO})$")
RE_UCET_CZK = re.compile(r"pro platbu v CZK (\d+/\d{4})")
RE_IBAN_CZK = re.compile(r"pro platbu v CZK \S+\s+IBAN:\s*(CZ\d{22})")
RE_PRESKOCIT = re.compile(r"^(K pozici |Zeme puvodu |CZK$|EUR$|_{10,}|\d{6}$)")
# patička stránky (adresa B+R, banka) a hlavička další stránky (odběratel, "Strana", číslo faktury, N / M)
RE_PATICKA = re.compile(r"^B\+R automatizace, spol\. s r\.o\.,")
RE_KONEC_HLAVICKY = re.compile(r"\b\d+ / \d+$")          # "… 17.12.2026 / 9001275480 2 / 2"
RE_PSC = re.compile(r"^\d{3} \d{2} \S")


@dataclass
class Pozice:
    pozice: str
    material: str
    mnozstvi: Decimal
    mj: str
    popis: str = ""
    cena_mj: Decimal | None = None
    celkem: Decimal | None = None


@dataclass
class Vysledek:
    cislo_faktury: str = ""
    datum_vystaveni: str = ""
    duzp: str = ""
    datum_splatnosti: str = ""
    typ: str = ""
    objednavka: str = ""
    objednavka_datum: str = ""
    potvrzeni_opravy: str = ""
    reference: dict = field(default_factory=dict)
    pozice: list = field(default_factory=list)
    zaklad: Decimal | None = None
    rozpis_dph: list = field(default_factory=list)
    celkem: Decimal | None = None
    mena: str = "CZK"
    cislo_uctu: str = ""
    iban: str = ""
    kontroly: list = field(default_factory=list)


def parsuj(text: str) -> Vysledek:
    v = Vysledek()
    radky = [r.strip() for r in text.splitlines()]
    v.typ = radky[0] if radky else ""
    akt: Pozice | None = None
    popis: list[str] = []
    v_polozkach = False
    prestavka = ""          # "" | "paticka" | "psc" – přeskakujeme zlom stránky uprostřed popisu

    def uzavri():
        nonlocal akt, popis
        if akt:
            akt.popis = " ".join(popis).strip()
            v.pozice.append(akt)
        akt, popis = None, []

    for i, r in enumerate(radky):
        nasl = radky[i + 1] if i + 1 < len(radky) else ""

        # --- hlavička ---
        if not v.cislo_faktury and (m := RE_CISLO_DATUM.search(r)):
            v.cislo_faktury, v.datum_vystaveni = m[1], iso(m[2])
            if d := RE_KONCI_DATEM.search(nasl):          # DUZP je zalomené na další řádek
                v.duzp = iso(d[1])
        if r.startswith("Referencni cislo ") and r[-1].isdigit():
            hodnota = nasl if not nasl.startswith("Referencni") else ""
            v.reference[r] = hodnota.replace(" |-", "").strip()
        if "Cislo objednavky / datum objednani" in r and (m := RE_OBJEDNAVKA.match(nasl)):
            v.objednavka, v.objednavka_datum, v.potvrzeni_opravy = m[1], iso(m[2]), m[3]
        if m := RE_SPLATNOST.search(r):
            v.datum_splatnosti = iso(m[1])

        # --- pozice ---
        if r.startswith("Poz.B&R material"):
            v_polozkach = True
            continue
        if v_polozkach:
            # --- zlom stránky: patička + hlavička další strany nepatří do popisu ---
            if RE_PATICKA.match(r):
                prestavka = "paticka"
                continue
            if prestavka:
                strukturni = (RE_POZICE.match(r) or RE_CENA.match(r) or RE_ZAKLAD.match(r)
                              or r.startswith(("Poz.B&R", "P_o_s_")))
                if not strukturni:
                    if prestavka == "paticka" and v.cislo_faktury and v.cislo_faktury in r \
                            and RE_KONEC_HLAVICKY.search(r):
                        prestavka = "psc"            # ještě řádek "253 01 Hostivice"
                    elif prestavka == "psc" and RE_PSC.match(r):
                        prestavka = ""
                    continue
                prestavka = ""
            if r.startswith("Poz.B&R") or r.startswith("P_o_s_"):
                continue
            if m := RE_POZICE.match(r):
                uzavri()
                akt = Pozice(pozice=m["poz"], material=m["mat"],
                             mnozstvi=num(m["mn"]) if "," in m["mn"] else Decimal(m["mn"]), mj=m["mj"])
                continue
            if akt and (m := RE_CENA.match(r)):
                akt.cena_mj, akt.celkem, v.mena = num(m["cena"]), num(m["celkem"]), m["mena"]
                continue
            if m := RE_ZAKLAD.match(r):
                uzavri()
                v_polozkach = False
                v.zaklad = num(m[1])
                continue
            if akt and not RE_PRESKOCIT.match(r) and not r.startswith("P_o_s_"):
                popis.append(r)
                continue

        # --- souhrn ---
        if m := RE_DPH.match(r):
            v.rozpis_dph.append({"sazba": num(m["sazba"]), "zaklad": num(m["zaklad"]), "dph": num(m["dph"])})
        if m := RE_CELKEM.match(r):
            v.celkem, v.mena = num(m["celkem"]), m["mena"]

    uzavri()

    # --- platba (patička, přes dva řádky) ---
    cely = " ".join(radky)
    if m := RE_UCET_CZK.search(cely):
        v.cislo_uctu = m[1]
    if m := RE_IBAN_CZK.search(cely):
        v.iban = m[1]

    zkontroluj(v)
    return v


def zkontroluj(v: Vysledek):
    k = v.kontroly

    def ok(nazev, a, b):
        k.append(("✔" if a == b else "✗") + f" {nazev}: {a} {'=' if a == b else '≠'} {b}")

    s_cenou = [p for p in v.pozice if p.celkem is not None]
    if v.zaklad is not None:
        ok("součet pozic = základ DPH", sum(p.celkem for p in s_cenou), v.zaklad)
    if v.rozpis_dph and v.celkem is not None:
        ok("základ + DPH = cena celkem", sum(x["zaklad"] + x["dph"] for x in v.rozpis_dph), v.celkem)
    if v.iban and v.cislo_uctu:
        cislo, banka = v.cislo_uctu.split("/")
        ok("IBAN odpovídá CZK účtu", (v.iban[4:8], v.iban[14:].lstrip("0")), (banka, cislo))
    for nazev in ("cislo_faktury", "duzp", "datum_splatnosti", "cislo_uctu"):
        if not getattr(v, nazev):
            k.append(f"✗ nenalezeno: {nazev} – změnil se formulář?")
