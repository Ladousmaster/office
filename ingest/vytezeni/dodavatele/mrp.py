"""
Parser tiskové šablony faktury z programu MRP (MRP-Informatics, Slušovice) – živnostníci a malé firmy.
Rozpozná se podle patičky "(C) MRP - Informatics". Text bez rozložení (pdfplumber).
Ověřeno na: Ing. Pavel Berka (faktura 22621).

  Dodavatel: IČ: 72023295 DIČ: CZ8301113249 DAŇOVÝ DOKLAD (FAKTURA) č.: 22621
  Fakturujeme Vám: MJ Počet MJ Cena MJ DPH Sleva Celk. bez DPH Celkem s DPH
  Lom Rožmitál - servis a výměna softstartérů CD1 a          ← název může začít na předchozím řádku
  KD1 hod 17 360,00 21% 6 120,00 7 405,20
  V sazbě 21% 6 920,00 1 453,20 8 373,20
  Celkem k úhradě CZK: 8 373,20
"""
import re

ZNACKA = re.compile(r"MRP\s*-\s*Informatics")

AMT = r"-?\d{1,3}(?: \d{3})*,\d{2}"
DATUM = r"(\d{1,2})\.(\d{1,2})\.(\d{4})"

RE_HLAVA = re.compile(r"Dodavatel:\s*IČ:\s*(\d{6,8})(?:\s+DIČ:\s*(\S+))?.*?č\.:\s*(\S+)")
RE_POLOZKA = re.compile(
    rf"^(?P<nazev>.*?)\s*(?P<mj>[^\W\d_][\w.]{{0,7}})\s+(?P<pocet>-?\d+(?:,\d+)?)\s+(?P<cena>{AMT})\s+"
    rf"(?P<sazba>\d+)%\s+(?:(?P<sleva>{AMT}|\d+(?:,\d+)?%)\s+)?(?P<zaklad>{AMT})\s+(?P<celkem>{AMT})$")
RE_POLOZKA_BEZ_DPH = re.compile(     # neplátce: bez sloupce DPH
    rf"^(?P<nazev>.*?)\s*(?P<mj>[^\W\d_][\w.]{{0,7}})\s+(?P<pocet>-?\d+(?:,\d+)?)\s+(?P<cena>{AMT})\s+"
    rf"(?:(?P<sleva>{AMT}|\d+(?:,\d+)?%)\s+)?(?P<celkem>{AMT})$")
RE_SAZBA = re.compile(rf"^V sazbě (\d+)%\s+({AMT})\s+({AMT})\s+({AMT})")
RE_K_UHRADE = re.compile(rf"Celkem k úhradě ([A-Z]{{3}}):\s*({AMT})")
RE_ZALOHY = re.compile(rf"(?:Odečteno zálohami|Uhrazeno zálohami|Zálohy)[^\d\n]*({AMT})")


def _c(s):
    return s.replace(" ", "").replace(",", ".") if s else None


def _d(m):
    return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}" if m else ""


def _r(rx, text):
    m = re.search(rx, text)
    return m[1].strip() if m else ""


def parsuj(text: str, ico_firmy: str = "") -> tuple[dict, list[str]]:
    kontroly = []
    radky = [r.strip() for r in text.splitlines()]
    hlava = RE_HLAVA.search(text)
    ico, dic, cislo = (hlava[1].zfill(8), hlava[2] or "", hlava[3]) if hlava else ("", "", "")

    # název dodavatele = první řádek po hlavičce bez dvojtečky
    nazev = ""
    if hlava:
        za = text[hlava.end():].splitlines()[1:8]
        nazev = next((r.strip() for r in za if r.strip() and ":" not in r), "")

    # položky
    polozky, cekajici = [], []
    v_polozkach = False
    for r in radky:
        if r.startswith("Fakturujeme Vám"):
            v_polozkach = True
            continue
        if not v_polozkach:
            continue
        if r.startswith(("Rozpis DPH", "Celkem k úhradě", "V sazbě", "Součet", "Celkem:")):
            break
        m = RE_POLOZKA.match(r) or RE_POLOZKA_BEZ_DPH.match(r)
        if m:
            popis = " ".join(cekajici + [m["nazev"]]).strip()
            cekajici = []
            zaklad = m.groupdict().get("zaklad") or m["celkem"]
            polozky.append({"artikl": "", "popis": popis, "mnozstvi": _c(m["pocet"]), "mj": m["mj"],
                            "cena_mj": _c(m["cena"]), "zaklad": _c(zaklad),
                            "sazba": m.groupdict().get("sazba") or "0"})
        elif r:
            cekajici.append(r)

    rozpis = [{"sazba": m[1], "zaklad": _c(m[2]), "dph": _c(m[3])}
              for r in radky if (m := RE_SAZBA.match(r))]
    mk = RE_K_UHRADE.search(text)
    mena, k_uhrade = (mk[1], _c(mk[2])) if mk else ("CZK", None)
    if not rozpis and k_uhrade:                     # neplátce DPH – vše osvobozeno
        rozpis = [{"sazba": "0", "zaklad": k_uhrade, "dph": "0"}]
    zalohy = _c(_r(RE_ZALOHY.pattern, text))

    d = {
        "dodavatel": {"nazev": nazev, "ico": ico, "dic": dic},
        "odberatel": {"ico": _r(r"Odběratel:\s*IČ:\s*(\d{6,8})", text).zfill(8) if "Odběratel:" in text else ""},
        "cislo_dokladu": cislo,
        "variabilni_symbol": _r(r"Variabilní symbol:\s*(\d+)", text) or cislo,
        "konstantni_symbol": _r(r"Konstantní symbol:\s*(\d+)", text),
        "datum_vystaveni": _d(re.search(r"Datum vystavení:\s*" + DATUM, text)),
        "duzp": _d(re.search(r"Datum uskutečnění zdanitelného plnění[^:]*:\s*" + DATUM, text)),
        "datum_splatnosti": _d(re.search(r"Datum splatnosti:\s*" + DATUM, text)),
        "mena": mena, "platce_dph": bool(dic) and any(r["sazba"] != "0" for r in rozpis),
        "prenesena": bool(re.search(r"přenesen\w*\s+daňov\w*\s+povinnost|§\s*92a", text, re.I)),
        "rozpis": rozpis, "zalohy": zalohy if zalohy and zalohy not in ("0.00", "-0.00") else None,
        "k_uhrade": k_uhrade,
        "cislo_uctu": _r(r"Číslo účtu:\s*((?:\d{1,6}-)?\d{2,10}\s*/\s*\d{4})", text).replace(" ", ""),
        "iban": _r(r"IBAN:\s*(CZ[\d ]{22,30})", text).replace(" ", "")[:24],
        "polozky": polozky,
    }

    # kontroly
    zaklady = sum(float(x["zaklad"]) for x in rozpis)
    if polozky:
        soucet = sum(float(p["zaklad"]) for p in polozky)
        kontroly.append(("✔" if abs(soucet - zaklady) <= 0.05 else "✗")
                        + f" součet {len(polozky)} položek {soucet:.2f} vs. základ {zaklady:.2f}")
        for p in polozky:
            if abs(float(p["mnozstvi"]) * float(p["cena_mj"]) - float(p["zaklad"])) > 0.05:
                kontroly.append(f"✗ položka „{p['popis'][:40]}“: {p['mnozstvi']} × {p['cena_mj']} ≠ {p['zaklad']}")
    else:
        kontroly.append("✗ nenalezena žádná položka – zkontrolujte ručně")
    if rozpis and k_uhrade:
        celkem = zaklady + sum(float(x["dph"]) for x in rozpis) - float(d["zalohy"] or 0)
        kontroly.append(("✔" if abs(celkem - float(k_uhrade)) <= 0.05 else "✗")
                        + f" základ + DPH = k úhradě: {celkem:.2f} / {k_uhrade}")
    for k in ("cislo_dokladu", "datum_splatnosti", "duzp"):
        if not d[k]:
            kontroly.append(f"✗ nenalezeno: {k}")
    return d, kontroly
