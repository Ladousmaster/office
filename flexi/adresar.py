"""
Synchronizace adresáře z ABRA Flexi: FlexiAdresa + FlexiUcet (kopie pro kontroly) a odběratelé pro vydané faktury.
ABRA je zdroj pravdy – data se při synchronizaci přepisují.
"""
import logging
import re

from django.core.validators import validate_email
from django.db import IntegrityError, transaction

from faktury.cesko import iban_platny, iban_z_uctu, ico_normalizuj, ucet_platny

from .client import FlexiClient
from .models import FlexiAdresa, FlexiUcet

log = logging.getLogger(__name__)

POLE_ADRESAR = ("id,kod,nazev,ic,dic,ulice,mesto,psc,stat,email,splatDny,typVztahuK,"
                "platceDph,nespolehlivyPlatce,canceled")
POLE_UCTY = "id,firma,buc,smerKod,iban,registered"


def _bool(x):
    return str(x).lower() == "true"


def _kod(ref):
    return str(ref or "").removeprefix("code:").strip()


def _email(x):
    for kus in re.split(r"[,;\s]+", str(x or "")):
        try:
            validate_email(kus)
            return kus
        except Exception:
            continue
    return ""


def _zeme(z):
    kod = _kod(z.get("stat"))
    if kod in ("", "CZ"):
        return "Česká republika"
    popis = str(z.get("stat@showAs") or kod)
    return popis.split(":", 1)[-1].strip()[:60]


def iban_uctu(ucet: str, iban: str) -> str:
    """Jednotný klíč pro porovnání účtů: IBAN (u českých účtů dopočtený z čísla)."""
    iban = (iban or "").replace(" ", "").upper()
    if iban and iban_platny(iban):
        return iban
    if ucet and ucet_platny(ucet):
        return iban_z_uctu(ucet)
    return ""


@transaction.atomic
def synchronizuj(firma) -> dict:
    from faktury.models import Odberatel

    c = FlexiClient(firma.flexi_kod)
    adresy = c.evidence("adresar", detail=f"custom:{POLE_ADRESAR}", limit=0)
    ucty = c.evidence("adresar-bankovni-ucet", detail=f"custom:{POLE_UCTY}", limit=0)
    stat = {"adres": 0, "uctu": 0, "odberatelu_novych": 0, "odberatelu_aktualizovanych": 0, "preskoceno": []}

    # --- adresář (kopie)
    videne = set()
    podle_kodu = {}
    for z in adresy:
        kod = _kod(z.get("kod"))
        if not kod:
            continue
        videne.add(kod)
        a, _ = FlexiAdresa.objects.update_or_create(firma=firma, kod=kod, defaults={
            "nazev": (z.get("nazev") or kod)[:255],
            "ico": ico_normalizuj(z.get("ic") or "")[:12],
            "dic": (z.get("dic") or "").replace(" ", "")[:20],
            "typ_vztahu": str(z.get("typVztahuK") or "")[:60],
            "platce_dph": _bool(z.get("platceDph")),
            "nespolehlivy": _bool(z.get("nespolehlivyPlatce")),
            "zruseno": _bool(z.get("canceled")),
        })
        podle_kodu[kod] = (a, z)
        stat["adres"] += 1
    FlexiAdresa.objects.filter(firma=firma).exclude(kod__in=videne).delete()

    # --- bankovní účty (kopie, přestavět celé)
    FlexiUcet.objects.filter(adresa__firma=firma).delete()
    nove = []
    for u in ucty:
        a = podle_kodu.get(_kod(u.get("firma")), (None,))[0]
        if not a:
            continue
        buc, banka = str(u.get("buc") or "").strip(), _kod(u.get("smerKod"))
        ucet = f"{buc}/{banka}" if buc and banka else ""
        nove.append(FlexiUcet(adresa=a, ucet=ucet[:40], iban=iban_uctu(ucet, u.get("iban"))[:34],
                              zverejneny=_bool(u.get("registered"))))
    FlexiUcet.objects.bulk_create(nove)
    stat["uctu"] = len(nove)

    # --- odběratelé pro vydané faktury (jen typ vztahu odběratel / odběratel+dodavatel)
    for kod, (a, z) in podle_kodu.items():
        if not a.je_odberatel:
            continue
        hodnoty = {
            "nazev": a.nazev[:200], "ico": a.ico, "dic": a.dic[:14],
            "ulice": (z.get("ulice") or "")[:200], "mesto": (z.get("mesto") or "")[:100],
            "psc": (z.get("psc") or "")[:10], "zeme": _zeme(z),
            "aktivni": not a.zruseno,
        }
        if (e := _email(z.get("email"))):
            hodnoty["email"] = e
        if str(z.get("splatDny") or "").isdigit():
            hodnoty["splatnost_dni"] = int(z["splatDny"])
        o = (Odberatel.objects.filter(firma=firma, flexi_kod=kod).first()
             or (Odberatel.objects.filter(firma=firma, ico=a.ico, flexi_kod="").first() if a.ico else None))
        try:
            with transaction.atomic():
                if o:
                    for k, v in hodnoty.items():
                        setattr(o, k, v)
                    o.flexi_kod = kod
                    o.save()
                    stat["odberatelu_aktualizovanych"] += 1
                else:
                    Odberatel.objects.create(firma=firma, flexi_kod=kod, **hodnoty)
                    stat["odberatelu_novych"] += 1
        except IntegrityError:
            stat["preskoceno"].append(f"{kod} (IČO {a.ico} už má jiný odběratel)")
    log.info("Adresář %s: %s", firma, stat)
    return stat


def kontrola_dodavatele(firma, ico: str, ucet: str, iban: str) -> tuple[list[dict], str]:
    """Kontroly přijaté faktury proti adresáři ABRY. Vrací (kontroly, název z ABRY)."""
    out = []
    if not ico:
        return out, ""
    a = FlexiAdresa.objects.filter(firma=firma, ico=ico, zruseno=False).prefetch_related("ucty").first()
    if not a:
        if FlexiAdresa.objects.filter(firma=firma).exists():
            out.append({"uroven": "varovani", "text": "Nový dodavatel – v adresáři ABRY zatím není (při zápisu se založí)."})
        return out, ""
    if a.nespolehlivy:
        out.append({"uroven": "chyba", "text": f"{a.nazev} je podle ABRY NESPOLEHLIVÝ PLÁTCE DPH – při platbě ručíte za jeho DPH."})
    klic = iban_uctu(ucet, iban)
    zname = list(a.ucty.all())
    if klic and zname:
        shoda = next((u for u in zname if u.iban == klic), None)
        if shoda:
            out.append({"uroven": "ok", "text": "Účet dodavatele souhlasí s adresářem ABRY."})
            if a.platce_dph and not shoda.zverejneny:
                out.append({"uroven": "varovani", "text": "Účet není podle ABRY zveřejněný v registru plátců DPH."})
        else:
            znam = ", ".join(u.ucet or u.iban for u in zname[:3])
            out.append({"uroven": "chyba", "text": f"POZOR: účet na faktuře NENÍ mezi účty dodavatele v ABŘE ({znam}). "
                                                    "Ověřte telefonicky u dodavatele – častý způsob podvodu."})
    elif klic and not zname:
        out.append({"uroven": "varovani", "text": "Dodavatel nemá v ABŘE žádný bankovní účet – nelze ověřit."})
    return out, a.nazev
