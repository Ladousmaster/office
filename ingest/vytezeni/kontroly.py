"""Kontroly vytěženého dokladu. Výsledek: [{"uroven": "ok"|"varovani"|"chyba", "text": "..."}]."""
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from faktury.cesko import iban_platny, iban_z_uctu, ico_platne, ucet_platny

TOLERANCE = Decimal("0.05")


def D(x) -> Decimal | None:
    if x in (None, ""):
        return None
    try:
        return Decimal(str(x)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def datum(x) -> date | None:
    if isinstance(x, date):
        return x
    try:
        return date.fromisoformat(str(x)[:10]) if x else None
    except ValueError:
        return None


def zkontroluj(d: dict, ico_firmy: str = "", duplicita: str = "", dnes: date | None = None) -> list[dict]:
    dnes = dnes or date.today()
    out = []

    def ok(t): out.append({"uroven": "ok", "text": t})
    def var(t): out.append({"uroven": "varovani", "text": t})
    def chyba(t): out.append({"uroven": "chyba", "text": t})

    dod = d.get("dodavatel") or {}
    # --- povinné údaje
    for klic, nazev in (("cislo_dokladu", "číslo dokladu dodavatele"), ("datum_vystaveni", "datum vystavení"),
                        ("k_uhrade", "částka k úhradě")):
        if d.get(klic) in (None, ""):
            chyba(f"Chybí {nazev}.")
    ico = (dod.get("ico") or "").replace(" ", "")
    dic = (dod.get("dic") or "").replace(" ", "")
    zahranicni = bool(re.match(r"^[A-Z]{2}", ico) or (dic[:2].isalpha() and dic[:2] != "CZ"))
    if zahranicni:
        vat = dic if dic[:2].isalpha() else ico
        ok(f"Zahraniční dodavatel – DIČ {vat} (IČO se nekontroluje).")
    elif not ico:
        chyba("Chybí IČO dodavatele.")
    elif not ico_platne(ico):
        chyba(f"IČO dodavatele {ico} nemá platný kontrolní součet.")

    # --- odběratel = my
    odb = re.sub(r"\D", "", (d.get("odberatel") or {}).get("ico", "") or "")
    if ico_firmy and odb:
        if odb.lstrip("0") == ico_firmy.lstrip("0"):
            ok("Odběratel na faktuře je tato firma.")
        else:
            chyba(f"Faktura je vystavena na IČO {odb}, ne na tuto firmu ({ico_firmy}).")

    # --- částky
    rozpis = d.get("rozpis") or []
    k_uhrade = D(d.get("k_uhrade"))
    zalohy = D(d.get("zalohy")) or Decimal(0)
    if rozpis and k_uhrade is not None:
        zaklad = sum(D(x.get("zaklad")) or 0 for x in rozpis)
        dph = sum(D(x.get("dph")) or 0 for x in rozpis)
        celkem = zaklad if d.get("prenesena") else zaklad + dph
        k_zaloze = "záloze" in (d.get("typ") or "")
        if k_zaloze and k_uhrade == 0:
            ok(f"Daňový doklad k záloze – uhrazeno zálohou ({celkem}).")
        elif abs(celkem - zalohy - k_uhrade) <= TOLERANCE:
            ok(f"Rozpis DPH sedí s částkou k úhradě ({k_uhrade}).")
        elif abs(celkem - zalohy - k_uhrade) <= Decimal("1.00"):
            var(f"Rozpis DPH {celkem} se liší od k úhradě {k_uhrade} o zaokrouhlení.")
        else:
            chyba(f"Rozpis DPH {celkem}{f' − zálohy {zalohy}' if zalohy else ''} ≠ k úhradě {k_uhrade}.")
        for x in rozpis:
            s, z, h = D(x.get("sazba")), D(x.get("zaklad")), D(x.get("dph"))
            if None not in (s, z, h) and not d.get("prenesena"):
                spoctena = (z * s / 100).quantize(Decimal("0.01"))
                if abs(spoctena - h) > TOLERANCE:
                    chyba(f"DPH {s} %: ze základu {z} vychází {spoctena}, na dokladu {h}.")
    elif d.get("prenesena") and k_uhrade:
        var(f"Přenesená daňová povinnost – DPH si samovyměříte, základ {k_uhrade} {d.get('mena', 'CZK')}.")
    elif d.get("platce_dph", True) and k_uhrade:
        var("Chybí rozpis DPH – doplňte základy a daň.")

    # --- data
    vyst, splat = datum(d.get("datum_vystaveni")), datum(d.get("datum_splatnosti"))
    if vyst and vyst > dnes:
        var(f"Datum vystavení {vyst:%d.%m.%Y} je v budoucnosti.")
    if vyst and splat and splat < vyst:
        chyba("Splatnost je dřív než vystavení.")
    if splat and splat < dnes and k_uhrade:
        var(f"Faktura je po splatnosti (od {splat:%d.%m.%Y}).")
    if not splat and k_uhrade:
        var("Chybí datum splatnosti.")

    # --- účet
    iban, ucet = (d.get("iban") or "").replace(" ", ""), d.get("cislo_uctu") or ""
    if iban:
        if not iban_platny(iban):
            chyba(f"IBAN {iban} nemá platný kontrolní součet.")
        elif ucet and iban.startswith("CZ") and iban_z_uctu(ucet) != iban:
            chyba(f"IBAN {iban} neodpovídá číslu účtu {ucet}.")
        else:
            ok("Bankovní účet je platný.")
    elif ucet:
        (ok if ucet_platny(ucet) else chyba)(f"Číslo účtu {ucet} " + ("je platné." if ucet_platny(ucet) else "nemá platný kontrolní součet."))
    elif k_uhrade and d.get("forma_uhrady", "prevod") == "prevod" and not zahranicni:
        var("Chybí bankovní účet dodavatele.")

    typ = d.get("typ") or ""
    if "zálohová" in typ:
        var("Zálohová faktura – nedaňový doklad, DPH z ní nárokovat nelze (až z daňového dokladu k platbě).")
    elif typ and typ != "faktura":
        var(f"Typ dokladu: {typ} – v ABRĚ se páruje se zálohou/fakturou, zápis zatím ručně.")
    if d.get("mena", "CZK") != "CZK":
        var(f"Faktura je v měně {d['mena']} – zápis do ABRY v cizí měně zatím ručně.")
    if d.get("prenesena"):
        var("Přenesená daňová povinnost – zápis do ABRY zatím ručně.")
    if duplicita:
        chyba(f"Duplicita: {duplicita}")
    return out
