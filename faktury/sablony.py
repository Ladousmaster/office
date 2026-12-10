"""Šablony faktur: uložení z faktury a vytvoření nového konceptu ze šablony."""
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import CiselnaRada, Faktura, Polozka, SablonaFaktury

MESICE = ["leden", "únor", "březen", "duben", "květen", "červen",
          "červenec", "srpen", "září", "říjen", "listopad", "prosinec"]
PROMENNE = "{mesic} {rok} {minuly_mesic} {minuly_rok} {ctvrtleti}"


def promenne(d: date) -> dict:
    minuly = (d.replace(day=1) - timedelta(days=1))
    return {"mesic": MESICE[d.month - 1], "rok": str(d.year),
            "minuly_mesic": MESICE[minuly.month - 1], "minuly_rok": str(minuly.year),
            "ctvrtleti": f"{(d.month - 1) // 3 + 1}. čtvrtletí {d.year}"}


def dosad(text: str, d: date) -> str:
    """Nahradí známé {proměnné}; neznámé složené závorky nechá být (žádný format() – bezpečné)."""
    for k, v in promenne(d).items():
        text = text.replace("{" + k + "}", v)
    return text


@transaction.atomic
def ze_faktury(f: Faktura, nazev: str, user) -> tuple[SablonaFaktury, bool]:
    """Uloží fakturu jako šablonu. Stejný název = přepsat (tak se mění položky šablony)."""
    hodnoty = {
        "odberatel": f.odberatel, "rada": f.rada, "forma_uhrady": f.forma_uhrady,
        "splatnost_dni": (f.datum_splatnosti - f.datum_vystaveni).days if f.datum_splatnosti else None,
        "konstantni_symbol": f.konstantni_symbol, "prenesena_dph": f.prenesena_dph, "zakazka": f.zakazka,
        "uvodni_text": f.uvodni_text, "poznamka": f.poznamka,
        "polozky": [{"popis": p.popis, "mnozstvi": str(p.mnozstvi), "mj": p.mj, "cena_mj": str(p.cena_mj),
                     "sazba_dph": str(p.sazba_dph)} for p in f.polozky.order_by("poradi", "pk")],
    }
    s, nova = SablonaFaktury.objects.update_or_create(firma=f.firma, nazev=nazev.strip()[:100],
                                                      defaults=hodnoty, create_defaults={**hodnoty, "vytvoril": user})
    return s, nova


@transaction.atomic
def nova_faktura(s: SablonaFaktury, user, dnes: date | None = None) -> Faktura:
    dnes = dnes or timezone.localdate()
    udaje = getattr(s.firma, "fakturacni_udaje", None)
    dni = s.splatnost_dni if s.splatnost_dni is not None else (s.odberatel.splatnost_dni or (udaje.splatnost_dni if udaje else 14))
    rada = s.rada or CiselnaRada.objects.filter(firma=s.firma).order_by("-vychozi").first() \
        or CiselnaRada.objects.create(firma=s.firma)
    platce = bool(udaje and udaje.platce_dph)
    f = Faktura.objects.create(
        firma=s.firma, rada=rada, odberatel=s.odberatel, datum_vystaveni=dnes, duzp=dnes,
        datum_splatnosti=dnes + timedelta(days=dni), forma_uhrady=s.forma_uhrady,
        konstantni_symbol=s.konstantni_symbol, prenesena_dph=s.prenesena_dph and platce,
        zakazka=dosad(s.zakazka, dnes), uvodni_text=dosad(s.uvodni_text, dnes), poznamka=dosad(s.poznamka, dnes),
        vytvoril=user,
    )
    for i, p in enumerate(s.polozky):
        Polozka.objects.create(faktura=f, poradi=i, popis=dosad(p.get("popis", ""), dnes),
                               mnozstvi=Decimal(p.get("mnozstvi") or 1), mj=p.get("mj", ""),
                               cena_mj=Decimal(p.get("cena_mj") or 0),
                               sazba_dph=Decimal(p.get("sazba_dph") or 0) if platce else Decimal(0))
    f.prepocitej()
    s.naposledy_pouzito = timezone.now()
    s.save(update_fields=["naposledy_pouzito"])
    return f
