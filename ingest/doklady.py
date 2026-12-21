"""Služby kolem přijatých dokladů: vytěžení zprávy, kontroly, výchozí hodnoty."""
import logging
from decimal import Decimal

from django.db import transaction

from .models import PrijataZprava, PrijatyDoklad, TypDokladu
from .vytezeni import vytez
from .vytezeni.kontroly import D, datum, zkontroluj

log = logging.getLogger(__name__)


def _ico_firmy(firma):
    ico, dic = firma.ico, firma.dic
    if not ico:
        try:
            u = firma.fakturacni_udaje
            ico, dic = u.ico, dic or u.dic
        except Exception:
            pass
    return ico or "", dic or ""


def _rozpis_do_poli(rozpis):
    p = {"zaklad_zakl": Decimal(0), "dph_zakl": Decimal(0), "zaklad_sniz": Decimal(0),
         "dph_sniz": Decimal(0), "zaklad_osv": Decimal(0)}
    nezname = []
    for x in rozpis:
        s, z, h = D(x.get("sazba")), D(x.get("zaklad")) or Decimal(0), D(x.get("dph")) or Decimal(0)
        if s == 21:
            p["zaklad_zakl"] += z; p["dph_zakl"] += h
        elif s == 12:
            p["zaklad_sniz"] += z; p["dph_sniz"] += h
        elif s == 0:
            p["zaklad_osv"] += z
        else:
            nezname.append(f"{s} %")
    return p, nezname


def _vychozi_typ(firma, ico, druh="faktura"):
    """Typ dokladu pro ABRU: musí odpovídat druhu (faktura / záloha / …); u faktur si pamatuje volbu u dodavatele."""
    typy = TypDokladu.objects.filter(firma=firma, aktivni=True, druh=druh)
    if ico:
        posledni = (PrijatyDoklad.objects.filter(firma=firma, dodavatel_ico=ico, typ_dokladu__in=typy)
                    .exclude(stav=PrijatyDoklad.Stav.ZAMITNUTO).order_by("-vytvoreno").first())
        if posledni:
            return posledni.typ_dokladu
    return typy.order_by("-vychozi", "kod").first()


def _doplnit_z_ares(d):
    if d.dodavatel_ico and not d.dodavatel_nazev:
        try:
            from flexi.models import FlexiAdresa
            with transaction.atomic():   # savepoint – chyba tady nesmí shodit celé vytěžení
                a = FlexiAdresa.objects.filter(firma=d.firma, ico=d.dodavatel_ico).first()
        except Exception as e:
            log.warning("Adresář ABRY nedostupný: %s", e)
            a = None
        if a:
            d.dodavatel_nazev, d.dodavatel_dic = a.nazev[:255], d.dodavatel_dic or a.dic[:14]
            return
        try:
            from faktury.ares import nacti
            a = nacti(d.dodavatel_ico)
            d.dodavatel_nazev = a["nazev"]
            d.dodavatel_dic = d.dodavatel_dic or a.get("dic", "")
        except Exception as e:
            log.info("ARES pro %s: %s", d.dodavatel_ico, e)


def prepocitej_kontroly(d: PrijatyDoklad, ulozit=True, i_duplikat=True):
    ico, _ = _ico_firmy(d.firma)
    odb = (d.puvodni.get("odberatel") or {}).get("ico", "")
    data = {
        "dodavatel": {"ico": d.dodavatel_ico}, "odberatel": {"ico": odb},
        "typ": d.typ_isdoc, "cislo_dokladu": d.cislo_dokladu,
        "datum_vystaveni": d.datum_vystaveni, "datum_splatnosti": d.datum_splatnosti,
        "k_uhrade": d.k_uhrade, "zalohy": d.zalohy, "rozpis": d.rozpis(), "prenesena": d.prenesena,
        "platce_dph": bool(d.dodavatel_dic), "mena": d.mena,
        "cislo_uctu": d.cislo_uctu, "iban": d.iban,
    }
    dupl = ""
    if d.dodavatel_ico and d.cislo_dokladu:
        jiny = (PrijatyDoklad.objects.filter(firma=d.firma, dodavatel_ico=d.dodavatel_ico,
                                             cislo_dokladu=d.cislo_dokladu)
                .exclude(pk=d.pk).exclude(stav=PrijatyDoklad.Stav.ZAMITNUTO).first())
        if jiny:
            if i_duplikat and jiny.stav == PrijatyDoklad.Stav.KE_KONTROLE:
                prepocitej_kontroly(jiny, i_duplikat=False)   # ať duplicitu vidí oba doklady
            dupl = (f"doklad {d.cislo_dokladu} od tohoto dodavatele už je v systému ({jiny.get_stav_display().lower()}, "
                    f"přijat {jiny.vytvoreno:%d.%m.%Y %H:%M}, zdroj {jiny.zdroj or '?'}). Jeden z nich smažte – "
                    "ponechte ten z ISDOC/parseru, je přesnější než LLM.")
    k = zkontroluj(data, ico_firmy=ico, duplicita=dupl)
    for p in d.puvodni.get("_poznamky", []):
        if p.startswith("✗"):
            k.append({"uroven": "varovani", "text": "Vytěžení: " + p.lstrip("✗ ")})
    for s in d.puvodni.get("_nezname_sazby", []):
        k.append({"uroven": "chyba", "text": f"Neznámá sazba DPH {s} – rozepište ručně."})
    if d.priloha_id and d.priloha.duplicita:
        k.append({"uroven": "varovani", "text": "Stejný soubor PDF už dříve přišel."})
    if not d.typ_dokladu_id:
        k.append({"uroven": "chyba", "text": "Vyberte typ dokladu pro ABRU."})
    elif d.typ_dokladu.druh != d.druh_isdoc:
        k.append({"uroven": "chyba", "text": f"Typ {d.typ_dokladu.kod} ({d.typ_dokladu.get_druh_display()}) neodpovídá "
                                             f"dokladu ({d.typ_isdoc or 'faktura'})."})
    try:
        from flexi.adresar import kontrola_dodavatele
        with transaction.atomic():   # savepoint
            k += kontrola_dodavatele(d.firma, d.dodavatel_ico, d.cislo_uctu, d.iban)[0]
    except Exception as e:  # kontrola je bonus, nesmí shodit vytěžení
        log.warning("Kontrola proti adresáři ABRY: %s", e)
    try:
        from .auto import poznamka_auto
        with transaction.atomic():
            if (pozn := poznamka_auto(d, k)):
                k.append(pozn)
    except Exception as e:
        log.warning("Kontrola automatického zápisu: %s", e)
    d.kontroly = k
    if ulozit:
        d.save(update_fields=["kontroly", "zmeneno"])
    return k


@transaction.atomic
def vytez_zpravu(z: PrijataZprava, znovu=False, llm=True) -> list[PrijatyDoklad]:
    """
    Vytěží přílohy zprávy a založí doklady ke kontrole. Schválené/zapsané doklady nikdy nepřepisuje.
    llm=False (webový požadavek): rychlé zdroje hned; když by bylo potřeba LLM, zpráva zůstane
    ve stavu Přijato a vytěží ji ingest na pozadí. Vrací pak prázdný seznam.
    """
    if z.firma_id is None:
        return []
    if z.doklady.exists():
        if not znovu:
            return list(z.doklady.all())
        if z.doklady.exclude(stav__in=[PrijatyDoklad.Stav.KE_KONTROLE, PrijatyDoklad.Stav.ZAMITNUTO]).exists():
            raise ValueError("Zpráva už má schválený nebo zapsaný doklad – znovu vytěžit nejde.")
        z.doklady.all().delete()

    prilohy = list(z.prilohy.all())
    vstup = []
    for p in prilohy:
        with p.soubor.open("rb") as f:
            vstup.append((p.nazev, f.read()))
    ico, dic = _ico_firmy(z.firma)
    vysledky = vytez(vstup, ico_firmy=ico, dic_firmy=dic, llm_povoleno=llm)
    if any(v.get("llm_pozdeji") for v in vysledky):
        z.stav = PrijataZprava.Stav.PRIJATO
        z.save(update_fields=["stav"])
        return []

    doklady = []
    for v in vysledky:
        x = v["data"]
        pole, nezname = _rozpis_do_poli(x.get("rozpis") or [])
        d = PrijatyDoklad(
            firma=z.firma, zprava=z, priloha=prilohy[v["pdf"]] if v["pdf"] is not None else None,
            zdroj=v["zdroj"], typ_isdoc=x.get("typ") or "",
            dodavatel_nazev=(x["dodavatel"].get("nazev") or "")[:255],
            dodavatel_ico=(x["dodavatel"].get("ico") or "")[:12],
            dodavatel_dic=(x["dodavatel"].get("dic") or "")[:14],
            cislo_dokladu=(x.get("cislo_dokladu") or "")[:40],
            variabilni_symbol=(x.get("variabilni_symbol") or "")[:10],
            konstantni_symbol=(x.get("konstantni_symbol") or "")[:10],
            datum_vystaveni=datum(x.get("datum_vystaveni")), duzp=datum(x.get("duzp")),
            datum_splatnosti=datum(x.get("datum_splatnosti")),
            mena=(x.get("mena") or "CZK")[:3], prenesena=bool(x.get("prenesena")),
            zalohy=D(x.get("zalohy")) or Decimal(0), k_uhrade=D(x.get("k_uhrade")),
            cislo_uctu=(x.get("cislo_uctu") or "")[:40], iban=(x.get("iban") or "")[:34],
            reference=(x.get("reference") or "")[:255],
            polozky=x.get("polozky") or [],
            puvodni={**x, "_poznamky": v["poznamky"], "_nezname_sazby": nezname},
            **pole,
        )
        if not d.popis and d.polozky:
            prvni = (d.polozky[0].get("popis") or "")[:200]
            d.popis = prvni + (f" (+{len(d.polozky) - 1} pol.)" if len(d.polozky) > 1 else "")
        _doplnit_z_ares(d)
        d.typ_dokladu = _vychozi_typ(z.firma, d.dodavatel_ico, d.druh_isdoc)
        d.save()
        prepocitej_kontroly(d)
        doklady.append(d)

    z.stav = PrijataZprava.Stav.VYTEZENO
    z.save(update_fields=["stav"])
    return doklady


def vytez_cekajici(limit=50) -> int:
    from .auto import zpracuj_automaticky
    n = 0
    for z in PrijataZprava.objects.filter(stav=PrijataZprava.Stav.PRIJATO, firma__isnull=False)[:limit]:
        try:
            nove = vytez_zpravu(z)
            n += 1
        except Exception:
            log.exception("Vytěžení zprávy %s selhalo", z.pk)
            continue
        zpracuj_automaticky(nove)
    return n
