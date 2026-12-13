"""
Načtení zakázek z ABRA Flexi (evidence 'zakazka'). ABRA řídí kód, název, zákazníka, termíny a stav;
rozpočet, plánované náklady a poznámka se vedou jen v aplikaci a synchronizace je nepřepisuje.
Názvy polí se berou opatrně (detail=full + více kandidátů), protože se mezi verzemi Flexi liší.
"""
import logging
from datetime import date

from flexi.client import FlexiClient

from .models import Zakazka

log = logging.getLogger(__name__)


def _kod(ref):
    return str(ref or "").removeprefix("code:").strip()


def _prvni(z, *klice):
    for k in klice:
        v = z.get(k)
        if v not in (None, "", []):
            return v
    return None


def _datum(v):
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _stav(z):
    if str(z.get("canceled", "")).lower() == "true":
        return Zakazka.Stav.UZAVRENA
    t = " ".join(str(z.get(k, "")) for k in ("stavZakazky", "stavZakazky@showAs", "vyhodnoceni",
                                             "vyhodnoceni@showAs", "stavZakazkyK", "stavZakazkyK@showAs")).lower()
    if any(s in t for s in ("ukonč", "ukonc", "uzavř", "uzavr", "hotov", "dokonč")):
        return Zakazka.Stav.DOKONCENA
    if any(s in t for s in ("zruš", "zrus", "storno", "neúspě", "neuspe")):
        return Zakazka.Stav.ZRUSENA
    if any(s in t for s in ("nabíd", "nabid", "příprav", "priprav", "poptáv")):
        return Zakazka.Stav.PRIPRAVA
    return Zakazka.Stav.ROZPRACOVANA


def synchronizuj(firma) -> dict:
    from faktury.models import Odberatel
    data = FlexiClient(firma.flexi_kod).evidence("zakazka", detail="full", limit=0)
    stat = {"nove": 0, "aktualizovane": 0}
    for z in data:
        kod = _kod(z.get("kod"))
        if not kod:
            continue
        firma_kod = _kod(z.get("firma"))
        odberatel = Odberatel.objects.filter(firma=firma, flexi_kod=firma_kod).first() if firma_kod else None
        hodnoty = {
            "nazev": (z.get("nazev") or kod)[:200],
            "flexi_kod": kod[:30],
            "zahajeni": _datum(_prvni(z, "datZahaj", "datZahajeni", "datOd", "platiOd")),
            "ukonceni": _datum(_prvni(z, "datUkon", "datUkonc", "datPlUkon", "datPlan", "datDo", "platiDo")),
        }
        if odberatel:
            hodnoty["odberatel"] = odberatel
        zak = Zakazka.objects.filter(firma=firma, flexi_kod=kod).first() or \
            Zakazka.objects.filter(firma=firma, kod=kod).first()
        if zak:
            for k, v in hodnoty.items():
                setattr(zak, k, v)
            # stav z ABRY přebíráme, jen když ABRA říká něco jiného než "rozpracovaná" (vlastní stav v aplikaci nepřepisovat zbytečně)
            s = _stav(z)
            if s != Zakazka.Stav.ROZPRACOVANA:
                zak.stav = s
            zak.save()
            stat["aktualizovane"] += 1
        else:
            Zakazka.objects.create(firma=firma, kod=kod[:30], stav=_stav(z), **hodnoty)
            stat["nove"] += 1
    log.info("Zakázky z ABRY %s: %s", firma, stat)
    return stat
