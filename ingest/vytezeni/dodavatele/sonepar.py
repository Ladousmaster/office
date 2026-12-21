"""
Parser faktur Sonepar Česká republika spol. s r.o. (IČO 47450436) – PDF bez ISDOC, bez LLM.

Struktura (pdfplumber, bez layoutu):
  Registrace u Krajského soudu … 265225706 18.12.2026 1.1.2027 18.12.2026   ← číslo, vystavení, splatnost, DUZP
  Objednávka zákazníka 2859881 Číslo dodávky 2641428209 Číslo objednávky 2610371491
  1 6019977 1338710000 1 KS 4 056,13 21,00 4 056,13                          ← řádek, položka, název, mn., MJ, cena, DPH %, celkem
  PJ ADV TNAW                                                                ← popis (i přes zlom stránky)
  RP Recyklační poplatek 2,00 20,00                                          ← volitelně
  S.kód zboží …
  Položky celkem CZK …
  Základ 1 0,00 35 504,22 35 504,22 / DPH 1 21,00 0,00 7 455,89 7 455,89    ← rekapitulace (poslední číslo = tato faktura)
  CELKEM CZK 42 960,11
"""
import re
from dataclasses import dataclass, field
from decimal import Decimal

CISLO = r"-?\d{1,3}(?: \d{3})*,\d{2}"
DATUM = r"\d{1,2}\.\d{1,2}\.\d{4}"


def num(s: str) -> Decimal:
    return Decimal(s.replace(" ", "").replace(",", "."))


def iso(d: str) -> str:
    dd, mm, rrrr = d.split(".")
    return f"{rrrr}-{int(mm):02d}-{int(dd):02d}"


RE_HLAVICKA = re.compile(rf"(\d{{9,10}}) ({DATUM}) ({DATUM}) ({DATUM})$")
RE_POLOZKA = re.compile(
    rf"^(?P<radek>\d+) (?P<cislo>\d+) (?P<nazev>.+?) (?P<mn>\d+(?:,\d+)?) (?P<mj>[A-Za-z]{{1,4}}) "
    rf"(?P<cena>{CISLO}) (?P<sazba>\d+,\d{{2}}) (?P<celkem>{CISLO})$")
RE_RP = re.compile(rf"^RP Recyklační poplatek ({CISLO}) ({CISLO})$")
RE_OBJ = re.compile(r"^Objednávka zákazníka (.+?) Číslo dodávky (\S+) Číslo objednávky (\S+)$")
RE_ZAKLAD = re.compile(r"^Základ (\d) ")
RE_DPH = re.compile(r"^DPH (\d) (\d+,\d{2}) ")
RE_CASTKA = re.compile(rf"(?<![\d,]){CISLO}")         # částka; nezačne uprostřed předchozí částky
RE_CELKEM = re.compile(rf"^CELKEM CZK ({CISLO})$")
RE_UCET = re.compile(r"Č\.bankov\.účtu: (\d+(?:-\d+)?/\d{4})")
RE_IBAN = re.compile(r"Číslo IBAN: (CZ\d{22})")
RE_PRESKOCIT = re.compile(r"^(S\.kód zboží|Řádek Čís\.položky|množství DPH|Evidenční číslo dokladu|"
                          r"Částka poplatku|Objednávka celkem)")


@dataclass
class Polozka:
    artikl: str
    nazev: str
    mnozstvi: Decimal
    mj: str
    cena_mj: Decimal
    sazba: Decimal
    celkem: Decimal
    recyklace: Decimal = Decimal("0")
    popis: list = field(default_factory=list)


@dataclass
class Vysledek:
    cislo: str = ""
    datum_vystaveni: str = ""
    datum_splatnosti: str = ""
    duzp: str = ""
    objednavky: list = field(default_factory=list)
    polozky: list = field(default_factory=list)
    zaklady: dict = field(default_factory=dict)      # index sazby → základ
    dph: dict = field(default_factory=dict)          # index sazby → (sazba, DPH)
    celkem: Decimal | None = None
    cislo_uctu: str = ""
    iban: str = ""
    kontroly: list = field(default_factory=list)

    @property
    def rozpis(self):
        return [{"sazba": self.dph[i][0], "zaklad": self.zaklady.get(i, Decimal(0)), "dph": self.dph[i][1]}
                for i in sorted(self.dph)]


def parsuj(text: str) -> Vysledek:
    v = Vysledek()
    akt: Polozka | None = None
    for r in (x.strip() for x in text.splitlines()):
        if not v.cislo and (m := RE_HLAVICKA.search(r)):
            v.cislo, v.datum_vystaveni, v.datum_splatnosti, v.duzp = m[1], iso(m[2]), iso(m[3]), iso(m[4])
            continue
        if m := RE_OBJ.match(r):
            akt = None
            v.objednavky.append(m[3])
            continue
        if m := RE_POLOZKA.match(r):
            akt = Polozka(artikl=m["cislo"], nazev=m["nazev"], mnozstvi=num(m["mn"]) if "," in m["mn"] else Decimal(m["mn"]),
                          mj=m["mj"], cena_mj=num(m["cena"]), sazba=num(m["sazba"]), celkem=num(m["celkem"]))
            v.polozky.append(akt)
            continue
        if r.startswith("Položky celkem"):
            akt = None
            continue
        if m := RE_ZAKLAD.match(r):                    # poslední sloupec = čistá částka
            v.zaklady[m[1]] = num(RE_CASTKA.findall(r[m.end():])[-1])
            continue
        if m := RE_DPH.match(r):
            v.dph[m[1]] = (num(m[2]), num(RE_CASTKA.findall(r[m.end():])[-1]))
            continue
        if m := RE_CELKEM.match(r):
            v.celkem = num(m[1])
            continue
        if akt is not None:
            if m := RE_RP.match(r):
                akt.recyklace += num(m[2])
            elif not RE_PRESKOCIT.match(r):
                akt.popis.append(r)              # popis, i když přeteče na další stránku
    if m := RE_UCET.search(text):
        v.cislo_uctu = m[1]
    if m := RE_IBAN.search(text):
        v.iban = m[1]
    zkontroluj(v)
    return v


def zkontroluj(v: Vysledek):
    k = v.kontroly

    def ok(nazev, a, b):
        k.append(("✔" if a == b else "✗") + f" {nazev}: {a} {'=' if a == b else '≠'} {b}")

    zaklad = sum(v.zaklady.values(), Decimal(0))
    if v.polozky:
        ok("položky + recyklační poplatky = základ", sum(p.celkem + p.recyklace for p in v.polozky), zaklad)
    if v.celkem is not None:
        ok("základ + DPH = celkem", zaklad + sum(d for _, d in v.dph.values()), v.celkem)
    for p in v.polozky:
        if (p.mnozstvi * p.cena_mj).quantize(Decimal("0.01")) != p.celkem:
            k.append(f"✗ položka {p.artikl}: {p.mnozstvi} × {p.cena_mj} ≠ {p.celkem}")
    for nazev in ("cislo", "datum_splatnosti", "duzp"):
        if not getattr(v, nazev):
            k.append(f"✗ nenalezeno: {nazev} – změnil se formulář?")
    if not v.polozky:
        k.append("✗ nenalezena žádná položka – změnil se layout?")
