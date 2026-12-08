"""
Opatrné předvyplnění z textu PDF, když dodavatel nemá parser ani nepomohlo LLM.
Bere jen to, co jde spolehlivě poznat a ověřit (kontrolní součty). Zbytek nechá prázdný.
"""
import re

from faktury.cesko import iban_platny, ico_platne, ucet_platny

DATUM = r"(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})"
CASTKA = r"(-?\d{1,3}(?:[ . ]\d{3})*,\d{2}|-?\d+,\d{2})"


def _castka(s):
    return s.replace(" ", "").replace(" ", "").replace(".", "").replace(",", ".")


def _prvni(rx, text, flags=re.I):
    m = re.search(rx, text, flags)
    return m


def ucet(text: str) -> str:
    """Číslo účtu v CZK (ne EUR). Vrací '123-456/0800' jen s platným kontrolním součtem."""
    m = _prvni(r"(?:č(?:íslo|\.)\s*(?:bankovního\s*)?účtu|bankovní\s*účet|účet)(?:\s*pro\s*CZK)?\s*:?\s*"
               r"((?:\d{1,6}-)?\d{2,10})(?:\s*/\s*(\d{4}))?", text)
    if not m:
        return ""
    cislo, banka = m[1], m[2]
    if not banka and (b := _prvni(r"kód\s*banky\s*:?\s*(\d{4})", text)):
        banka = b[1]
    if not banka:
        return ""
    u = f"{cislo}/{banka}"
    return u if ucet_platny(u) else ""


def predvypln(text: str, ico_firmy: str = "", dic_firmy: str = "") -> dict:
    d = {"dodavatel": {}, "odberatel": {}}
    vlastni_ico = (ico_firmy or "").lstrip("0")

    # IČO: první platné, které není naše. Naše IČO na faktuře = odběratel.
    for m in re.finditer(r"\bIČ(?:O)?\s*:?\s*(\d{6,8})\b", text):
        ico = m[1].zfill(8)
        if not ico_platne(ico):
            continue
        if vlastni_ico and ico.lstrip("0") == vlastni_ico:
            d["odberatel"]["ico"] = ico
        elif not d["dodavatel"].get("ico"):
            d["dodavatel"]["ico"] = ico
    for m in re.finditer(r"\bDIČ\s*:?\s*(CZ\s?\d{8,10})\b", text):
        dic = m[1].replace(" ", "")
        if dic != (dic_firmy or "").replace(" ", "") and not d["dodavatel"].get("dic"):
            d["dodavatel"]["dic"] = dic

    if m := _prvni(r"(?:číslo\s*(?:daňového\s*)?(?:dokladu|faktury)|faktura\s*(?:číslo|č\.))\s*:?\s*([A-Z0-9][\w/-]{2,30})", text):
        d["cislo_dokladu"] = m[1]
    if m := _prvni(r"(?:variabilní\s*symbol|\bVS)\s*:?\s*(\d{1,10})\b", text):
        d["variabilni_symbol"] = m[1]
    if m := _prvni(r"(?:konstantní\s*symbol|\bKS)\s*:?\s*(\d{1,10})\b", text):
        d["konstantni_symbol"] = m[1]
    for klic, rx in (("datum_vystaveni", r"datum\s*vystavení"),
                     ("datum_splatnosti", r"(?:datum\s*)?splatnost(?:i)?"),
                     ("duzp", r"(?:DUZP|datum\s*(?:uskut\.?|uskutečnění)?\s*(?:zd\.|zdanitelného)\s*pln[ěeĕ]ní)")):
        if m := _prvni(rx + r"[^\d\n]{0,25}" + DATUM, text):
            d[klic] = f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"
    if m := _prvni(r"(?:celkem\s*k\s*úhradě|k\s*úhradě|celkem\s*k\s*zaplacení)[^\d\n-]{0,20}" + CASTKA, text):
        d["k_uhrade"] = _castka(m[1])
    # jediná sazba DPH a sedí to matematicky → rozpis
    dane = re.findall(r"(\d{1,2})\s?%\s*DPH\s*:?\s*" + CASTKA, text, re.I)
    if len(dane) == 1 and d.get("k_uhrade"):
        from decimal import Decimal
        sazba, dph = Decimal(dane[0][0]), Decimal(_castka(dane[0][1]))
        zaklad = Decimal(d["k_uhrade"]) - dph
        if abs((zaklad * sazba / 100).quantize(Decimal("0.01")) - dph) <= Decimal("0.05"):
            d["rozpis"] = [{"sazba": str(sazba), "zaklad": str(zaklad), "dph": str(dph)}]
    if re.search(r"neplátce\s*DPH|není\s*plátcem\s*DPH", text, re.I):
        d["platce_dph"] = False
    if re.search(r"přenesen\w*\s*daňov\w*\s*povinnost|§\s*92a", text, re.I):
        d["prenesena"] = True

    if u := ucet(text):
        d["cislo_uctu"] = u
    ibany = {re.sub(r"\s", "", i) for i in re.findall(r"\bCZ\d{2}(?:\s?\d{4}){5}\b", text)}
    ibany = {i for i in ibany if iban_platny(i)}
    if len(ibany) == 1 and not re.search(r"IBAN[^\n]{0,40}EUR|EUR[^\n]{0,40}IBAN", text):
        d["iban"] = ibany.pop()
    return d
