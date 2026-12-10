"""
Parser faktur vystavených naší vlastní aplikací office.rudolf.cz (faktury/pdf.py).
Šablonu známe přesně – plátce DPH, přenesená daňová povinnost i neplátce.
Text s rozložením (pdfplumber layout=True).
"""
import re

from faktury.cesko import iban_z_uctu, ucet_platny

AMT = r"-?\d{1,3}(?:[ \u00a0]\d{3})*,\d{2}"
DATUM = r"(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})"


def je_nase(text: str) -> bool:
    return bool(re.search(r"CELKEM K ÚHRADĚ", text) and re.search(r"Forma úhrady", text)
                and re.search(r"\S+ · strana \d", text) and re.search(r"DODAVATEL\s*\n\s*ODBĚRATEL", text))


def _c(s):
    return s.replace(" ", "").replace("\u00a0", "").replace(",", ".") if s else None


def _d(m):
    return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}" if m else ""


def _r(rx, text):
    m = re.search(rx, text, re.M)
    return m[1].strip() if m else ""


def parsuj(text: str, ico_firmy: str = "") -> tuple[dict, list[str]]:
    kontroly = []
    vlastni = (ico_firmy or "").lstrip("0")
    radky = [r.strip() for r in text.splitlines() if r.strip()]

    # Dodavatel a odběratel: sloupce se v textu střídají (nejdřív dodavatel, pak odběratel)
    nazvy = ["", ""]
    if "ODBĚRATEL" in radky:
        i = radky.index("ODBĚRATEL")
        nazvy = [radky[i + 1] if len(radky) > i + 1 else "", radky[i + 2] if len(radky) > i + 2 else ""]
    ica = [m.zfill(8) for m in re.findall(r"IČO:\s*(\d{6,8})", text)]
    dice = re.findall(r"DIČ:\s*(CZ\d{8,10})", text)
    radky_ico = [r for r in radky if r.startswith("IČO:")]
    dod_i = 0
    if vlastni and ica and ica[0].lstrip("0") == vlastni:
        dod_i = 1      # naše IČO je první → my jsme dodavatel (nemělo by v přijatých nastat)
    dod_ico = ica[dod_i] if len(ica) > dod_i else ""
    odb_ico = ica[1 - dod_i] if len(ica) > 1 - dod_i else ""
    dod_dic = ""
    if len(radky_ico) > dod_i:
        m = re.search(r"DIČ:\s*(CZ\d{8,10})", radky_ico[dod_i])
        dod_dic = m[1] if m else ""

    neplatce = "není plátcem DPH" in text
    prenesena = bool(re.search(r"přenesení daňové povinnosti|§\s*92a", text))

    rozpis = []
    for m in re.finditer(rf"^\s*(\d+)\s?%\s+({AMT})\s+({AMT}|—)\s+({AMT})", text, re.M):
        rozpis.append({"sazba": m[1], "zaklad": _c(m[2]), "dph": "0" if m[3] == "—" else _c(m[3])})

    m = re.search(rf"CELKEM K ÚHRADĚ[\s\S]*?({AMT})\s+(Kč|EUR|USD)", text)
    k_uhrade = _c(m[1]) if m else None
    mena = {"Kč": "CZK"}.get(m[2], m[2]) if m else "CZK"
    if neplatce and k_uhrade and not rozpis:
        rozpis = [{"sazba": "0", "zaklad": k_uhrade, "dph": "0"}]

    polozky = []
    rx = re.compile(rf"^\s*(?P<popis>\S.*?)\s+(?P<mn>-?\d[\d ]*(?:,\d+)?)\s+(?P<mj>[^\d\s%]\S*)\s+(?P<cena>{AMT})\s+"
                    rf"(?:(?P<sazba>\d+)\s?%\s+)?(?P<zaklad>{AMT})\s*$", re.M)
    for p in rx.finditer(text):
        polozky.append({"artikl": "", "popis": p["popis"].rstrip(" ,"), "mnozstvi": _c(p["mn"]), "mj": p["mj"],
                        "cena_mj": _c(p["cena"]), "zaklad": _c(p["zaklad"]),
                        "sazba": p["sazba"] or ("0" if neplatce else "")})

    ucet = _r(r"Číslo účtu\s+((?:\d{1,6}-)?\d{2,10}/\d{4})", text)
    d = {
        "dodavatel": {"nazev": nazvy[dod_i], "ico": dod_ico, "dic": dod_dic},
        "odberatel": {"nazev": nazvy[1 - dod_i], "ico": odb_ico},
        "cislo_dokladu": _r(r"^\s*Faktura[^\n]*\n\s*(\S+)", text),
        "variabilni_symbol": _r(r"Variabilní symbol\s+(\d+)", text),
        "konstantni_symbol": _r(r"Konstantní symbol\s+(\d+)", text),
        "datum_vystaveni": _d(re.search(r"Datum vystavení\s+" + DATUM, text)),
        "duzp": _d(re.search(r"Datum zdan\. plnění \(DUZP\)\s+" + DATUM, text)),
        "datum_splatnosti": _d(re.search(r"Datum splatnosti\s+" + DATUM, text)),
        "mena": mena, "platce_dph": not neplatce, "prenesena": prenesena,
        "rozpis": rozpis, "k_uhrade": k_uhrade,
        "cislo_uctu": ucet, "iban": iban_z_uctu(ucet) if ucet and ucet_platny(ucet) else "",
        "reference": _r(r"Zakázka / objednávka\s+(.+)$", text),
        "polozky": polozky,
    }
    if not d["duzp"] and neplatce:
        d["duzp"] = d["datum_vystaveni"]
    soucet = sum(float(p["zaklad"]) for p in polozky)
    zaklady = sum(float(r["zaklad"]) for r in rozpis)
    if polozky and abs(soucet - zaklady) > 0.05:
        kontroly.append(f"✗ součet položek {soucet:.2f} ≠ základy {zaklady:.2f}")
    elif polozky:
        kontroly.append(f"✔ součet {len(polozky)} položek sedí")
    return d, kontroly
