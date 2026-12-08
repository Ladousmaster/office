"""
Vytěžení přijatých faktur. Pořadí zdrojů:
  1. ISDOC jako příloha e-mailu
  2. ISDOC vložený v PDF
  3. parser konkrétního dodavatele (podle IČO v textu PDF)
  4. lokální LLM (Ollama), pokud je nastavené
  5. nic – doklad k ručnímu vyplnění (text PDF je aspoň uložen pro hledání)

Tato vrstva nezná Django modely: dostane seznam příloh, vrátí seznam dokladů (dict).
"""
import io
import zipfile
from dataclasses import asdict
from decimal import Decimal

from . import dodavatele, heuristika, isdoc, llm, pdf

PRAZDNY = {
    "dodavatel": {"nazev": "", "ico": "", "dic": ""}, "odberatel": {"nazev": "", "ico": "", "dic": ""},
    "typ": "", "cislo_dokladu": "", "variabilni_symbol": "", "konstantni_symbol": "",
    "datum_vystaveni": "", "duzp": "", "datum_splatnosti": "",
    "mena": "CZK", "platce_dph": True, "prenesena": False,
    "rozpis": [], "zalohy": None, "k_uhrade": None,
    "cislo_uctu": "", "iban": "", "reference": "", "polozky": [],
}


def _json(x):
    """Decimal → str, aby šel doklad uložit do JSONField."""
    if isinstance(x, Decimal):
        return str(x)
    if isinstance(x, dict):
        return {k: _json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_json(v) for v in x]
    return x


def _doplnit(d: dict) -> dict:
    out = {**PRAZDNY, **{k: v for k, v in d.items() if v is not None or k in ("k_uhrade", "zalohy")}}
    out["dodavatel"] = {**PRAZDNY["dodavatel"], **(d.get("dodavatel") or {})}
    out["odberatel"] = {**PRAZDNY["odberatel"], **(d.get("odberatel") or {})}
    out["dodavatel"]["ico"] = (out["dodavatel"]["ico"] or "").replace(" ", "")
    if out["dodavatel"]["ico"].isdigit():
        out["dodavatel"]["ico"] = out["dodavatel"]["ico"].zfill(8)
    out["rozpis"] = slouc_rozpis(out["rozpis"])
    return _json(out)


def slouc_rozpis(rozpis: list) -> list:
    """Sečte řádky se stejnou sazbou (Rittal: zboží + recyklační příspěvek) a vynechá nulové řádky."""
    souhrn: dict[Decimal, list[Decimal]] = {}
    for x in rozpis or []:
        try:
            s = Decimal(str(x.get("sazba") or 0)).normalize()
            z, h = Decimal(str(x.get("zaklad") or 0)), Decimal(str(x.get("dph") or 0))
        except Exception:
            continue
        if z == 0 and h == 0:
            continue
        a = souhrn.setdefault(s, [Decimal(0), Decimal(0)])
        a[0] += z
        a[1] += h
    return [{"sazba": format(s, "f"), "zaklad": z.quantize(Decimal("0.01")), "dph": h.quantize(Decimal("0.01"))}
            for s, (z, h) in sorted(souhrn.items(), reverse=True)]


def _isdoc_xml(nazev: str, data: bytes) -> bytes:
    if nazev.lower().endswith(".isdocx") or data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            jmeno = next(n for n in z.namelist() if n.lower().endswith(".isdoc"))
            if z.getinfo(jmeno).file_size > 20 * 1024 * 1024:
                raise ValueError("ISDOC v ZIPu je podezřele velký")
            return z.read(jmeno)
    return data


def z_isdoc(nazev: str, data: bytes) -> tuple[dict, list[str]]:
    v = isdoc.parsuj(_isdoc_xml(nazev, data))
    d = {
        "typ": v.typ,
        "dodavatel": asdict(v.dodavatel), "odberatel": asdict(v.odberatel),
        "cislo_dokladu": v.cislo_faktury, "variabilni_symbol": v.variabilni_symbol or v.cislo_faktury,
        "konstantni_symbol": v.konstantni_symbol,
        "datum_vystaveni": v.datum_vystaveni, "duzp": v.duzp, "datum_splatnosti": v.datum_splatnosti,
        "mena": v.mena, "platce_dph": v.platce_dph,
        "rozpis": v.rozpis_dph, "zalohy": v.zaplacene_zalohy, "k_uhrade": v.celkem_k_uhrade,
        "cislo_uctu": v.cislo_uctu, "iban": v.iban,
        "reference": ", ".join(b or a for a, b in v.objednavky if a or b),
        "poznamka": v.poznamka,
        "polozky": [{"artikl": p.artikl, "popis": p.popis, "mnozstvi": p.mnozstvi, "mj": p.mj,
                     "cena_mj": p.cena_mj, "zaklad": p.zaklad, "sazba": p.sazba} for p in v.polozky],
    }
    return _doplnit(d), v.kontroly


def je_isdoc(nazev: str, data: bytes) -> bool:
    n = nazev.lower()
    if n.endswith((".isdoc", ".isdocx")):
        return True
    return n.endswith(".xml") and b"isdoc.cz/namespace" in data[:4000]


def vytez(prilohy: list[tuple[str, bytes]], ico_firmy: str = "", dic_firmy: str = "",
          llm_povoleno: bool = True) -> list[dict]:
    """
    prilohy: [(název souboru, obsah)] jedné zprávy.
    Vrací [{"data": doklad, "zdroj": str, "pdf": index PDF přílohy nebo None, "poznamky": [str]}].
    llm_povoleno=False: pomalé LLM se nevolá; doklad, který by ho potřeboval, dostane "llm_pozdeji": True.
    """
    pdfka = [i for i, (n, b) in enumerate(prilohy) if b[:5] == b"%PDF-" or n.lower().endswith(".pdf")]
    vysledky, videne = [], set()

    def pridej(data, zdroj, pdf_i, poznamky):
        klic = (data["dodavatel"]["ico"], data["cislo_dokladu"])
        if all(klic) and klic in videne:
            return
        videne.add(klic)
        vysledky.append({"data": data, "zdroj": zdroj, "pdf": pdf_i, "poznamky": poznamky})

    def k_pdf(nazev):
        """PDF se stejným jménem jako ISDOC, jinak jediné / první PDF."""
        kmen = nazev.rsplit(".", 1)[0].lower()
        for i in pdfka:
            if prilohy[i][0].rsplit(".", 1)[0].lower() == kmen:
                return i
        return pdfka[0] if pdfka else None

    # 1. samostatné ISDOC
    for nazev, data in prilohy:
        if je_isdoc(nazev, data):
            try:
                d, k = z_isdoc(nazev, data)
                pridej(d, "isdoc", k_pdf(nazev), k)
            except Exception as e:
                vysledky.append({"data": _doplnit({}), "zdroj": "chyba", "pdf": k_pdf(nazev),
                                 "poznamky": [f"✗ ISDOC {nazev} se nepodařilo přečíst: {e}"]})
    pouzita_pdf = {v["pdf"] for v in vysledky}

    # 2.–5. PDF bez ISDOC
    rucne = None   # první PDF, které nejde vytěžit – použije se, jen když se nevytěží nic jiného
    for i in pdfka:
        if i in pouzita_pdf:
            continue
        nazev, data = prilohy[i]
        poznamky = []
        vlozene = pdf.vlozene_isdoc(data)
        if vlozene:
            try:
                d, k = z_isdoc(*vlozene[0])
                pridej(d, "isdoc v PDF", i, k)
                continue
            except Exception as e:
                poznamky.append(f"✗ ISDOC vložený v PDF nejde přečíst: {e}")

        t = pdf.text(data)
        if len(t.strip()) < 50:
            rucne = rucne or (i, poznamky + ["✗ PDF nemá textovou vrstvu (sken) – vyplňte ručně."])
            continue
        parser = dodavatele.najdi(t)
        if parser:
            jmeno, fn, layout = parser
            try:
                d, k = fn(pdf.text(data, layout=True) if layout else t, ico_firmy=ico_firmy)
                if not d.get("cislo_uctu") and not d.get("iban"):
                    d["cislo_uctu"] = heuristika.ucet(t)
                pridej(_doplnit(d), f"parser {jmeno}", i, poznamky + k)
                continue
            except Exception as e:
                poznamky.append(f"✗ parser {jmeno} selhal: {e}")
        if llm.dostupne() and not llm_povoleno:
            vysledky.append({"data": _doplnit({}), "zdroj": "čeká na LLM", "pdf": i, "poznamky": [],
                             "llm_pozdeji": True})
            continue
        d = llm.vytez(pdf.text(data, layout=True)) if llm.dostupne() else None
        if d:
            pridej(_doplnit(d), "LLM", i, poznamky)
            continue
        rucne = rucne or (i, poznamky + [
            "Pro tohoto dodavatele zatím není parser ani LLM – předvyplněno z textu, zkontrolujte vše."],
            heuristika.predvypln(t, ico_firmy, dic_firmy))

    if not vysledky and rucne:
        pridej(_doplnit(rucne[2] if len(rucne) > 2 else {}), "ručně", rucne[0], rucne[1])
    return vysledky
