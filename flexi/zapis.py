"""
Zápis schválené přijaté faktury do ABRA Flexi (evidence faktura-prijata).
Položky se zapisují, když součet vytěžených položek po sazbách sedí na rekapitulaci DPH dokladu;
jinak (nebo s FLEXI_ZAPIS_POLOZKY=False) jen rekapitulace – ABRA si vytvoří jednu položku pro zaúčtování.
Číslo dokladu přidělí Flexi podle číselné řady typu dokladu. PDF se přiloží jako příloha.

Zatím NEzapisuje automaticky (vrátí ZapisChyba a nechá na ručním zápisu):
  cizí měnu, přenesenou daňovou povinnost, daňové doklady k zálohám a dobropisy, faktury s odečtenou zálohou.
Zálohovou fakturu zapisuje do typu s druhem zalohFaktura (např. ZÁLOHA).
"""
import logging
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .client import FlexiClient, FlexiError

log = logging.getLogger(__name__)
EVIDENCE = "faktura-prijata"


class ZapisChyba(Exception):
    pass


def _kontrola_pred_zapisem(d):
    if not d.firma.flexi_kod:
        raise ZapisChyba("Firma nemá nastavený kód ve Flexi.")
    if not d.typ_dokladu_id:
        raise ZapisChyba("Chybí typ dokladu.")
    if d.mena != "CZK":
        raise ZapisChyba("Faktura v cizí měně – zapište ručně.")
    if d.prenesena:
        raise ZapisChyba("Přenesená daňová povinnost – zapište ručně.")
    if d.druh_isdoc not in ("faktura", "zalohFaktura"):
        raise ZapisChyba(f"{d.typ_isdoc} – zapište ručně (párování se zálohou).")
    if d.typ_dokladu.druh != d.druh_isdoc:
        raise ZapisChyba(f"Typ {d.typ_dokladu.kod} neodpovídá dokladu ({d.typ_isdoc or 'faktura'}).")
    if d.zalohy:
        raise ZapisChyba("Faktura s odečtenou zálohou – zapište ručně.")
    if not (d.dodavatel_ico and d.cislo_dokladu and d.datum_vystaveni and d.k_uhrade is not None):
        raise ZapisChyba("Chybí povinné údaje (IČO, číslo, datum vystavení, částka).")
    soucet = d.zaklad_celkem + d.dph_celkem
    if abs(soucet - d.k_uhrade) > Decimal("1.00"):
        raise ZapisChyba(f"Součet základů a DPH {soucet} nesedí s částkou k úhradě {d.k_uhrade}.")


def _najdi_dodavatele(c: FlexiClient, d) -> str | None:
    """Odkaz na dodavatele v adresáři ABRY podle IČO ("code:KOD"), nebo None."""
    nalezeni = c.najdi("adresar", f"ic = {c.hodnota(d.dodavatel_ico)}", "id,kod,nazev")
    if not nalezeni:
        return None
    kod = (nalezeni[0].get("kod") or "").removeprefix("code:")
    return f"code:{kod}" if kod else str(nalezeni[0]["id"])


def _zaloz_dodavatele(c: FlexiClient, d) -> str:
    novy = {"nazev": d.dodavatel_nazev or d.dodavatel_ico, "ic": d.dodavatel_ico}
    if d.dodavatel_dic:
        novy["dic"] = d.dodavatel_dic
    try:
        return c.zapis("adresar", novy)
    except FlexiError as e:
        raise ZapisChyba(f"Dodavatele {d.dodavatel_ico} se nepodařilo založit v adresáři ABRY: {e}")


TYP_SAZBY = {21: "typSzbDph.dphZakl", 12: "typSzbDph.dphSniz", 0: "typSzbDph.dphOsv"}
SETINA = Decimal("0.01")


def _dec(x):
    try:
        return Decimal(str(x)) if x not in (None, "") else None
    except Exception:
        return None


def polozky_pro_flexi(d) -> tuple[list[dict] | None, str]:
    """Položky ve formátu Flexi, nebo (None, důvod) – pak se zapíše jen rekapitulace."""
    pol = d.polozky or []
    if not pol:
        return None, "doklad nemá vytěžené položky"
    zaklady = {21: d.zaklad_zakl or 0, 12: d.zaklad_sniz or 0, 0: d.zaklad_osv or 0}
    sazby_dokladu = [s for s, z in zaklady.items() if z]
    soucty = {21: Decimal(0), 12: Decimal(0), 0: Decimal(0)}
    out = []
    for p in pol:
        zaklad = _dec(p.get("zaklad"))
        if zaklad is None:
            return None, "položka bez částky"
        sazba = _dec(p.get("sazba"))
        if sazba is None:
            if len(sazby_dokladu) != 1:
                return None, "položka bez sazby DPH a doklad má víc sazeb"
            sazba = sazby_dokladu[0]
        sazba = int(sazba)
        if sazba not in TYP_SAZBY:
            return None, f"neznámá sazba {sazba} %"
        soucty[sazba] += zaklad
        mn, cena = _dec(p.get("mnozstvi")), _dec(p.get("cena_mj"))
        nazev = " ".join(x for x in (p.get("artikl") or "", p.get("popis") or "") if x).strip() or "Položka"
        if mn and cena is not None and (mn * cena).quantize(SETINA) == zaklad.quantize(SETINA):
            mnoz, cena_mj = mn, cena
        else:                       # sleva, zaokrouhlení… – raději 1 × celková částka, ať sedí základ
            mnoz, cena_mj = Decimal(1), zaklad
            if mn and mn != 1:
                nazev = f"{nazev} ({mn.normalize()} {p.get('mj') or ''})".rstrip()
        r = {"nazev": nazev[:255], "mnozMj": str(mnoz), "cenaMj": str(cena_mj),
             "typCenyDphK": "typCeny.bezDph", "typSzbDphK": TYP_SAZBY[sazba], "typPolozkyK": "typPolozky.obecny"}
        if d.zakazka:
            r["zakazka"] = f"code:{d.zakazka}"
        out.append(r)
    for s, z in zaklady.items():
        if abs(soucty[s] - Decimal(z)) > SETINA:
            return None, f"položky v sazbě {s} % dávají {soucty[s]}, rekapitulace {z}"
    return out, ""


def sestav(d, firma_ref: str) -> dict:
    z = {
        "typDokl": f"code:{d.typ_dokladu.kod}",
        "firma": firma_ref,
        "cisDosle": d.cislo_dokladu,
        "datVyst": d.datum_vystaveni.isoformat(),
        "mena": "code:CZK",
        "bezPolozek": True,
        "sumZklZakl": str(d.zaklad_zakl), "sumDphZakl": str(d.dph_zakl),
        "sumZklSniz": str(d.zaklad_sniz), "sumDphSniz": str(d.dph_sniz),
        "sumOsv": str(d.zaklad_osv),
        "popis": (d.popis or f"{d.dodavatel_nazev} {d.cislo_dokladu}")[:255],
        "poznam": f"Vytěženo v office.rudolf.cz ({d.zdroj}), doklad #{d.pk}."
                  + (f" Reference: {d.reference}" if d.reference else ""),
    }
    if d.variabilni_symbol:
        z["varSym"] = d.variabilni_symbol
    if d.konstantni_symbol:
        z["konSym"] = f"code:{d.konstantni_symbol.zfill(4)}"
    if d.datum_splatnosti:
        z["datSplat"] = d.datum_splatnosti.isoformat()
    if d.duzp:
        z["duzpPuv"] = d.duzp.isoformat()
    if d.zakazka:
        z["zakazka"] = f"code:{d.zakazka}"
    if d.cislo_uctu and "/" in d.cislo_uctu:
        ucet, banka = d.cislo_uctu.split("/")
        z["buc"], z["smerKod"] = ucet, f"code:{banka}"
    elif d.iban:
        z["iban"] = d.iban
    if getattr(settings, "FLEXI_ZAPIS_POLOZKY", True):
        polozky, _duvod = polozky_pro_flexi(d)
        if polozky:
            z["bezPolozek"] = False
            for k in ("sumZklZakl", "sumDphZakl", "sumZklSniz", "sumDphSniz", "sumOsv"):
                z.pop(k)
            z["polozkyFaktury"] = polozky
    return z


def zapis_prijatou(d, uzivatel=None, dry_run=False) -> str:
    """Zapíše doklad do Flexi. Vrací číslo dokladu v ABRĚ. Při chybě uloží chybu k dokladu a vyhodí ZapisChyba."""
    from ingest.models import PrijatyDoklad
    try:
        _kontrola_pred_zapisem(d)
        c = FlexiClient(d.firma.flexi_kod)

        dodavatel = _najdi_dodavatele(c, d)

        # už ve Flexi je? (např. zapsal ještě wFlow) – nepsat podruhé, jen propojit
        if dodavatel:
            for x in c.najdi(EVIDENCE, f"cisDosle = {c.hodnota(d.cislo_dokladu)}", "id,kod,firma,cisDosle"):
                if str(x.get("firma", "")).split(" ")[0] in (dodavatel, dodavatel.removeprefix("code:")):
                    if dry_run:
                        return f"(už v ABRĚ existuje jako {x.get('kod')})"
                    _uloz(d, x["id"], x.get("kod", ""), uzivatel,
                          "Doklad už v ABRĚ byl – propojeno, nezapisováno znovu.")
                    return d.flexi_kod
        elif dry_run:
            dodavatel = "(nový dodavatel – při zápisu se založí v adresáři)"
        else:
            dodavatel = _zaloz_dodavatele(c, d)

        zaznam = sestav(d, dodavatel)
        if dodavatel.startswith("("):      # dry-run s novým dodavatelem – firma ještě v adresáři není
            del zaznam["firma"]
        novy_id = c.zapis(EVIDENCE, zaznam, dry_run=dry_run)
        if dry_run:
            return "(dry-run v pořádku)"
        kod, poznamka = "", ""
        nacteno = c.evidence(f"{EVIDENCE}/{novy_id}", detail="custom:id,kod,sumCelkem")
        if nacteno:
            kod = nacteno[0].get("kod", "")
            celkem = _dec(nacteno[0].get("sumCelkem"))
            if "polozkyFaktury" in zaznam and celkem is not None and abs(celkem - d.k_uhrade) > Decimal("0.005"):
                poznamka = (f"ABRA z položek spočítala celkem {celkem}, faktura {d.k_uhrade} "
                            f"(rozdíl {celkem - d.k_uhrade}) – zkontrolujte zaokrouhlení DPH v ABŘE.")
        _uloz(d, novy_id, kod, uzivatel, poznamka)
        if d.priloha_id:
            try:
                with d.priloha.soubor.open("rb") as f:
                    c.priloha(EVIDENCE, novy_id, d.priloha.nazev, f.read())
            except Exception as e:  # doklad je zapsaný – příloha je bonus
                log.warning("Příloha k %s: %s", kod, e)
                PrijatyDoklad.objects.filter(pk=d.pk).update(chyba=f"Zapsáno, ale PDF se nepřiložilo: {e}")
        return kod
    except (FlexiError, ZapisChyba) as e:
        if not dry_run:
            d.stav, d.chyba = PrijatyDoklad.Stav.CHYBA, str(e)[:2000]
            d.save(update_fields=["stav", "chyba", "zmeneno"])
        raise ZapisChyba(str(e)) from e


@transaction.atomic
def _uloz(d, flexi_id, kod, uzivatel, poznamka):
    d.flexi_id, d.flexi_kod = str(flexi_id), kod
    d.stav, d.zapsano, d.zapsal, d.chyba = d.Stav.ZAPSANO, timezone.now(), uzivatel, poznamka
    d.save()
