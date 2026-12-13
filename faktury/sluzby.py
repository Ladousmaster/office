"""Operace nad fakturami: vystavení (číslování), PDF, odeslání, kopie."""
import re
from datetime import timedelta
from email.utils import formataddr

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.mail import EmailMessage
from django.db import IntegrityError, transaction
from django.utils import timezone

from . import pdf
from .cesko import kc
from .models import CiselnaRadaRok, Faktura, FakturacniUdaje


class ChybaFaktury(Exception):
    pass


def data_pro_pdf(f: Faktura) -> dict:
    """Vystavená faktura bere zmrazené údaje, koncept aktuální."""
    if f.dodavatel_udaje:
        dod = f.dodavatel_udaje
    else:
        u = getattr(f.firma, "fakturacni_udaje", None)
        dod = u.snapshot() if u else {"nazev": f.firma.nazev, "ico": f.firma.ico, "platce_dph": True}
    odb = f.odberatel_udaje or f.odberatel.snapshot()
    platce = dod.get("platce_dph", True)
    udaje = getattr(f.firma, "fakturacni_udaje", None)
    logo = udaje.logo.path if udaje and udaje.logo else None
    return {
        "cislo": f.cislo, "koncept": f.stav == Faktura.Stav.KONCEPT, "storno": f.stav == Faktura.Stav.STORNO,
        "dodavatel": dod, "odberatel": odb,
        "datum_vystaveni": f.datum_vystaveni, "duzp": f.duzp if platce else None,
        "datum_splatnosti": f.datum_splatnosti, "forma_uhrady": f.get_forma_uhrady_display(),
        "vs": f.variabilni_symbol, "ks": f.konstantni_symbol,
        "cislo_uctu": dod.get("cislo_uctu", ""), "iban": dod.get("iban", ""), "swift": dod.get("swift", ""),
        "zakazka": f.zakazka, "uvodni_text": f.uvodni_text, "poznamka": f.poznamka,
        "polozky": [{"popis": p.popis, "mnozstvi": p.mnozstvi, "mj": p.mj, "cena_mj": p.cena_mj,
                     "sazba": p.sazba_dph if platce else 0, "zaklad": p.zaklad} for p in f.polozky.all()],
        "rozpis": f.rozpis_dph(), "celkem": f.celkem, "prenesena": f.prenesena_dph,
        "logo_path": logo, "vystavil": (udaje.vystavil if udaje else ""),
    }


def pdf_bytes(f: Faktura) -> bytes:
    """Vystavená faktura → uložené PDF (neměnné). Koncept → vygenerovat náhled."""
    if f.pdf and f.stav != Faktura.Stav.STORNO:
        with f.pdf.open("rb") as fh:
            return fh.read()
    return pdf.generuj(data_pro_pdf(f))


def _vs_z_cisla(cislo: str) -> str:
    return re.sub(r"\D", "", cislo)[-10:]


@transaction.atomic
def vystavit(faktura_id: int) -> Faktura:
    f = Faktura.objects.select_for_update().select_related("firma", "odberatel", "rada").get(pk=faktura_id)
    if f.stav != Faktura.Stav.KONCEPT:
        raise ChybaFaktury("Vystavit lze jen koncept.")
    if not f.polozky.exists():
        raise ChybaFaktury("Faktura nemá žádné položky.")
    try:
        udaje = f.firma.fakturacni_udaje
    except FakturacniUdaje.DoesNotExist:
        raise ChybaFaktury("Nejdřív vyplňte fakturační údaje firmy (Nastavení).")
    if f.celkem <= 0:
        raise ChybaFaktury("Celková částka musí být kladná.")

    rok = f.datum_vystaveni.year
    try:
        with transaction.atomic():
            CiselnaRadaRok.objects.get_or_create(rada=f.rada, rok=rok)
    except IntegrityError:
        pass  # souběžně ho založil někdo jiný
    pocitadlo = CiselnaRadaRok.objects.select_for_update().get(rada=f.rada, rok=rok)
    if f.cislo:
        # ruční číslo z konceptu; když je to přesně další číslo řady, řadu posunout
        if f.cislo == f.rada.formatuj(rok, pocitadlo.posledni + 1):
            pocitadlo.posledni += 1
            pocitadlo.save(update_fields=["posledni"])
    else:
        pocitadlo.posledni += 1
        pocitadlo.save(update_fields=["posledni"])
        f.cislo = f.rada.formatuj(rok, pocitadlo.posledni)
    if Faktura.objects.filter(firma=f.firma, cislo=f.cislo).exclude(pk=f.pk).exists():
        raise ChybaFaktury(f"Číslo {f.cislo} už existuje – v Nastavení upravte příští číslo řady, "
                           "nebo zadejte číslo ručně u konceptu.")
    if not f.variabilni_symbol:
        f.variabilni_symbol = _vs_z_cisla(f.cislo)
    f.dodavatel_udaje = udaje.snapshot()
    f.odberatel_udaje = f.odberatel.snapshot()
    if not udaje.platce_dph:
        f.prenesena_dph = False
    f.stav = Faktura.Stav.VYSTAVENA
    f.vystaveno = timezone.now()
    f.save()
    f.prepocitej()
    f.pdf.save(f"{f.cislo}.pdf", ContentFile(pdf.generuj(data_pro_pdf(f))), save=True)
    return f


def odeslat(f: Faktura, komu: list[str], predmet: str, text: str, kopie_sobe: bool = True):
    if f.stav in (Faktura.Stav.KONCEPT, Faktura.Stav.STORNO):
        raise ChybaFaktury("Odeslat lze jen vystavenou fakturu.")
    udaje = f.firma.fakturacni_udaje
    zprava = EmailMessage(
        subject=predmet, body=text, from_email=formataddr((udaje.nazev, settings.DEFAULT_FROM_EMAIL)), to=komu,
        bcc=[udaje.email] if kopie_sobe and udaje.email else None,
        reply_to=[udaje.email] if udaje.email else None,
    )
    zprava.attach(f"Faktura_{f.cislo}.pdf", pdf_bytes(f), "application/pdf")
    zprava.send(fail_silently=False)
    f.odeslano = timezone.now()
    f.odeslano_komu = ", ".join(komu)[:300]
    if f.stav == Faktura.Stav.VYSTAVENA:
        f.stav = Faktura.Stav.ODESLANA
    f.save(update_fields=["odeslano", "odeslano_komu", "stav", "zmeneno"])


def vychozi_email(f: Faktura) -> tuple[str, str]:
    udaje = f.firma.fakturacni_udaje
    nazev = (f.dodavatel_udaje or {}).get("nazev") or udaje.nazev
    predmet = f"Faktura {f.cislo} – {nazev}"
    try:
        text = (udaje.text_emailu or "").format(
            cislo=f.cislo, castka=kc(f.celkem, "Kč"),
            splatnost=f"{f.datum_splatnosti.day}. {f.datum_splatnosti.month}. {f.datum_splatnosti.year}",
            firma=nazev)
    except (KeyError, IndexError, ValueError):
        text = udaje.text_emailu
    return predmet, text


@transaction.atomic
def pregeneruj(f: Faktura):
    """Po úpravě vystavené faktury: aktualizovat údaje odběratele a znovu vytvořit PDF (číslo zůstává)."""
    if f.stav == Faktura.Stav.KONCEPT:
        return
    if not f.variabilni_symbol:
        f.variabilni_symbol = _vs_z_cisla(f.cislo)
    f.odberatel_udaje = f.odberatel.snapshot()
    f.save(update_fields=["variabilni_symbol", "odberatel_udaje"])
    f.prepocitej()
    if f.pdf:
        f.pdf.delete(save=False)
    f.pdf.save(f"{f.cislo}.pdf", ContentFile(pdf.generuj(data_pro_pdf(f))), save=True)


def nastav_pristi_cislo(rada, rok: int, pristi: int):
    """Příští pořadové číslo řady v daném roce (navázání na dosavadní číslování)."""
    with transaction.atomic():
        p, _ = CiselnaRadaRok.objects.select_for_update().get_or_create(rada=rada, rok=rok)
        p.posledni = pristi - 1
        p.save(update_fields=["posledni"])


def kopie(f: Faktura, user) -> Faktura:
    """Nový koncept se stejnými položkami a dnešními daty (např. pro opakované fakturace)."""
    dnes = timezone.localdate()
    udaje = getattr(f.firma, "fakturacni_udaje", None)
    dni = f.odberatel.splatnost_dni or (udaje.splatnost_dni if udaje else 14)
    nova = Faktura.objects.create(
        firma=f.firma, rada=f.rada, odberatel=f.odberatel, datum_vystaveni=dnes, duzp=dnes,
        datum_splatnosti=dnes + timedelta(days=dni), forma_uhrady=f.forma_uhrady,
        konstantni_symbol=f.konstantni_symbol, prenesena_dph=f.prenesena_dph, zakazka=f.zakazka,
        evid_zakazka=f.evid_zakazka,
        uvodni_text=f.uvodni_text, poznamka=f.poznamka, vytvoril=user,
    )
    for p in f.polozky.all():
        p.pk = None
        p.faktura = nova
        p.save()
    nova.prepocitej()
    return nova

