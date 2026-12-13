"""
Automatický zápis přijatých faktur od důvěryhodných dodavatelů do ABRA Flexi.
Zapíše se jen doklad, který splní VŠECHNY pojistky (viz duvody_proti). Jinak zůstane ke kontrole
s vysvětlením, proč automaticky neprošel.
"""
import logging
from decimal import Decimal

from django.conf import settings
from django.db.models import Count, Q

from .models import DuveryhodnyDodavatel, PrijatyDoklad

log = logging.getLogger(__name__)

SPOLEHLIVE_ZDROJE = ("isdoc", "isdoc v PDF", "parser")
UCET_OK_TEXT = "Účet dodavatele souhlasí s adresářem ABRY."


def _ucet_overen(d: PrijatyDoklad, kontroly: list[dict]) -> bool:
    """Účet sedí s adresářem ABRY, nebo s účtem na dříve zapsané faktuře téhož dodavatele."""
    if any(k["uroven"] == "ok" and k["text"] == UCET_OK_TEXT for k in kontroly):
        return True
    if not (d.cislo_uctu or d.iban):
        return d.k_uhrade is not None and d.k_uhrade <= 0      # nic se neplatí (např. doklad k záloze)
    q = Q()
    if d.cislo_uctu:
        q |= Q(cislo_uctu=d.cislo_uctu)
    if d.iban:
        q |= Q(iban=d.iban)
    return PrijatyDoklad.objects.filter(q, firma=d.firma, dodavatel_ico=d.dodavatel_ico,
                                        stav=PrijatyDoklad.Stav.ZAPSANO).exclude(pk=d.pk).exists()


def duvody_proti(d: PrijatyDoklad, kontroly: list[dict] | None = None) -> tuple[DuveryhodnyDodavatel | None, list[str]]:
    kontroly = d.kontroly if kontroly is None else kontroly
    dd = DuveryhodnyDodavatel.objects.filter(firma=d.firma, ico=d.dodavatel_ico).first() if d.dodavatel_ico else None
    if not dd:
        return None, ["dodavatel není mezi důvěryhodnými"]
    proti = []
    if not dd.auto_zapis:
        proti.append("automatický zápis je u dodavatele vypnutý")
    if not d.zdroj.startswith(SPOLEHLIVE_ZDROJE):
        proti.append(f"data nejsou z ISDOC ani z parseru ({d.zdroj})")
    if d.stav != PrijatyDoklad.Stav.KE_KONTROLE:
        proti.append(f"stav {d.get_stav_display().lower()}")
    if any(k["uroven"] == "chyba" for k in kontroly):
        proti.append("kontroly hlásí chybu")
    if not _ucet_overen(d, kontroly):
        proti.append("bankovní účet není ověřený (nový nebo změněný)")
    if dd.limit is not None and (d.k_uhrade or Decimal(0)) > dd.limit:
        proti.append(f"částka {d.k_uhrade} je nad limitem {dd.limit}")
    if not (d.firma.flexi_kod and settings.FLEXI_USER and settings.FLEXI_PASSWORD):
        proti.append("firma nemá spojení s ABRA Flexi")
    return dd, proti


def poznamka_auto(d: PrijatyDoklad, kontroly: list[dict]) -> dict | None:
    """Řádek do kontrol – jen u důvěryhodného dodavatele: proč doklad automaticky (ne)prošel."""
    dd, proti = duvody_proti(d, kontroly)
    if not dd:
        return None
    if proti:
        return {"uroven": "info", "text": "Důvěryhodný dodavatel, ale automaticky nezapsáno: " + "; ".join(proti) + "."}
    return {"uroven": "info", "text": "Důvěryhodný dodavatel – splňuje podmínky automatického zápisu."}


def zpracuj_automaticky(doklady) -> int:
    """Po vytěžení: doklady od důvěryhodných dodavatelů, které splní pojistky, rovnou zapsat do ABRY."""
    from flexi.zapis import ZapisChyba, zapis_prijatou
    n = 0
    for d in doklady:
        d.refresh_from_db()
        dd, proti = duvody_proti(d)
        if not dd or proti:
            continue
        try:
            kod = zapis_prijatou(d, None)
            PrijatyDoklad.objects.filter(pk=d.pk).update(automaticky=True)
            log.info("Automaticky zapsáno: %s → %s", d, kod)
            n += 1
        except ZapisChyba as e:
            log.warning("Automatický zápis %s selhal: %s", d, e)   # doklad je ve stavu Chyba zápisu
    return n


def kandidati(firma, minimum=2):
    """Dodavatelé s aspoň `minimum` zapsanými doklady ze spolehlivých zdrojů, kteří ještě nejsou důvěryhodní."""
    duveryhodni = DuveryhodnyDodavatel.objects.filter(firma=firma).values_list("ico", flat=True)
    q = Q()
    for z in SPOLEHLIVE_ZDROJE:
        q |= Q(zdroj__startswith=z)
    return (PrijatyDoklad.objects.filter(q, firma=firma, stav=PrijatyDoklad.Stav.ZAPSANO, automaticky=False)
            .exclude(dodavatel_ico="").exclude(dodavatel_ico__in=duveryhodni)
            .values("dodavatel_ico").annotate(pocet=Count("id")).filter(pocet__gte=minimum).order_by("-pocet"))
