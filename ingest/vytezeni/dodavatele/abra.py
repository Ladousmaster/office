"""
Parser standardní tiskové šablony faktury z ABRA Flexi / ABRA Gen ("Vystaveno v systému ABRA").
Pracuje s textem s rozložením (pdfplumber layout=True), kde má každý údaj svůj popisek.
Ověřeno na: Sloupárna Majdalena (FV-2028/2026).
"""
import re

AMT = r"-?\d{1,3}(?:[  ]\d{3})*,\d{2}"
DATUM = r"(\d{1,2})\.(\d{1,2})\.(\d{4})"

ZNACKA = re.compile(r"Vystaveno\s+v\s+systému\s*ABRA", re.I)


def _c(s):
    return s.replace(" ", "").replace(" ", "").replace(",", ".") if s else None


def _d(m):
    return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}" if m else ""


def _r(rx, text, skupina=1):
    m = re.search(rx, text, re.I | re.M)
    return m[skupina].strip() if m else ""


def parsuj(text: str, ico_firmy: str = "") -> tuple[dict, list[str]]:
    kontroly = []
    vlastni = (ico_firmy or "").lstrip("0")
    ica = [i for i in re.findall(r"IČO?:\s*(\d{6,8})\b", text)]
    dodavatel_ico = next((i.zfill(8) for i in ica if i.lstrip("0") != vlastni), "")
    odberatel_ico = next((i.zfill(8) for i in ica if vlastni and i.lstrip("0") == vlastni), "")
    dic = [d.replace(" ", "") for d in re.findall(r"DIČ:\s*(CZ\s?\d{8,10})", text)]
    dodavatel_dic = next((d for d in dic if d[2:].lstrip("0") != vlastni), "")

    nazev = ""
    m = re.search(r"DODAVATEL:[^\n]*\n\s*([^\n]+)", text)
    if m:
        nazev = re.split(r"\s{3,}", m[1].strip())[0]

    rozpis = []
    for m in re.finditer(rf"(?:Základní|Snížená|2\.\s*snížená|Druhá\s+snížená)\s+sazba\s+(\d+)\s?%\s+({AMT})\s+({AMT})\s+({AMT})", text, re.I):
        rozpis.append({"sazba": m[1], "zaklad": _c(m[2]), "dph": _c(m[3])})
    for m in re.finditer(rf"^\s*(?:Osvobozeno|Osvobozená\s+plnění|Nulová\s+sazba)[^\n\d]*?({AMT})", text, re.I | re.M):
        rozpis.append({"sazba": "0", "zaklad": _c(m[1]), "dph": "0"})

    m = re.search(rf"Částka\s+k\s+úhradě\s+v\s+([A-Z]{{3}})\s+({AMT})", text, re.I)
    mena, k_uhrade = (m[1], _c(m[2])) if m else ("CZK", None)
    zalohy = _c(_r(rf"Na\s+zálohách\s+zaplaceno\s+({AMT})", text))
    celkem = _c(_r(rf"^\s*Celkem\s+({AMT})\s+{AMT}\s+{AMT}", text))

    polozky = []
    rx_pol = re.compile(
        rf"^\s*(?P<popis>\S.*?)\s+(?P<mn>-?\d[\d ]*,\d{{1,3}})\s*(?P<mj>[^\d\s]\S*)?\s+(?P<cena>-?\d[\d ]*,\d+)\s+"
        rf"(?P<zaklad>{AMT})\s+(?P<sazba>\d+)\s?%\s+(?P<dph>{AMT})\s+(?P<celkem>{AMT})\s*$", re.M)
    for m in rx_pol.finditer(text):
        if re.search(r"sazba|Celkem", m["popis"], re.I):
            continue
        mj = (m["mj"] or "").strip()
        polozky.append({"artikl": "", "popis": m["popis"].strip(), "mnozstvi": _c(m["mn"]),
                        "mj": "" if mj == "x" else mj, "cena_mj": _c(m["cena"]),
                        "zaklad": _c(m["zaklad"]), "sazba": m["sazba"]})

    d = {
        "dodavatel": {"nazev": nazev, "ico": dodavatel_ico, "dic": dodavatel_dic},
        "odberatel": {"ico": odberatel_ico},
        "cislo_dokladu": _r(r"Číslo:\s*(\S+)", text),
        "variabilni_symbol": _r(r"Variabilní\s+symbol:\s*(\d+)", text),
        "konstantni_symbol": _r(r"Konstantní\s+symbol:\s*(\d+)", text),
        "datum_vystaveni": _d(re.search(r"Datum\s+vystavení:\s*" + DATUM, text)),
        "duzp": _d(re.search(r"Datum\s+(?:plnění|uskutečnění\s+zdanitelného\s+plnění|zdan\.\s*plnění):\s*" + DATUM, text)),
        "datum_splatnosti": _d(re.search(r"Datum\s+splatnosti:\s*" + DATUM, text)),
        "mena": mena, "platce_dph": bool(rozpis and any(r["sazba"] != "0" for r in rozpis)) or bool(dodavatel_dic),
        "prenesena": bool(re.search(r"přenesen\w*\s+daňov\w*\s+povinnost|§\s*92a", text, re.I)),
        "rozpis": rozpis, "zalohy": zalohy if zalohy and zalohy != "0.00" else None, "k_uhrade": k_uhrade,
        "cislo_uctu": _r(r"Číslo\s+účtu:\s*((?:\d{1,6}-)?\d{2,10}/\d{4})", text),
        "iban": _r(r"IBAN:\s*(CZ\d{22})", text),
        "polozky": polozky,
    }
    # vlastní kontroly parseru
    soucet = sum(float(p["zaklad"]) for p in polozky)
    zaklady = sum(float(r["zaklad"]) for r in rozpis)
    if polozky and abs(soucet - zaklady) > 0.05:
        kontroly.append(f"✗ součet položek {soucet:.2f} ≠ základ v rekapitulaci {zaklady:.2f}")
    elif polozky:
        kontroly.append(f"✔ součet {len(polozky)} položek sedí s rekapitulací")
    if celkem and k_uhrade and not zalohy and celkem != k_uhrade:
        kontroly.append(f"✗ celkem {celkem} ≠ k úhradě {k_uhrade}")
    return d, kontroly
