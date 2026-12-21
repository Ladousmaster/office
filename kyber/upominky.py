"""
Upomínky e-mailem – spouští se denně (systemd timer → manage.py kyber_upominky).

Položka s termínem se připomene 30, 14, 7, 3, 1 a 0 dní předem a po termínu jednou týdně.
Každá odpovědná osoba dostane jeden souhrnný e-mail, kopie jde na adresy z Nastavení.
V pondělí jde na kopie ještě týdenní souhrn stavu (odpočet do konce lhůty, rozpracovaná opatření).
"""
import logging
from collections import defaultdict
from email.utils import formataddr

from django.conf import settings
from django.core.mail import EmailMessage
from django.utils import timezone

from .models import Dodavatel, Dokument, Incident, Nastaveni, Opatreni, Registrace, Riziko, Skoleni, Ukol

log = logging.getLogger(__name__)

STUPNE = {30, 14, 7, 3, 1, 0}


def ma_upomenout(termin, upomenuto, dnes) -> bool:
    if not termin:
        return False
    zbyva = (termin - dnes).days
    if upomenuto == dnes:
        return False
    if zbyva < 0:
        return upomenuto is None or (dnes - upomenuto).days >= 7
    return zbyva in STUPNE


def _polozky(firma, dnes):
    """[([objekty], osoba, text, termín)] k upomenutí. Hromadu neposouzených opatření se stejným
    termínem a osobou slučuje do jednoho řádku, ať e-mail nemá 80 řádků."""
    out = []
    hromada = defaultdict(list)
    for o in Opatreni.objects.filter(firma=firma, stav__in=[Opatreni.Stav.PLAN, Opatreni.Stav.NEPOSOUZENO]) \
            .select_related("odpovedna"):
        if not ma_upomenout(o.termin, o.upomenuto, dnes):
            continue
        if o.stav == Opatreni.Stav.NEPOSOUZENO:
            hromada[(o.termin, o.odpovedna)].append(o)
        else:
            out.append(([o], o.odpovedna, f"Opatření {o.kod}: {o.text}", o.termin))
    for (termin, osoba), seznam in hromada.items():
        if len(seznam) <= 3:
            out += [([o], osoba, f"Opatření {o.kod} (neposouzeno): {o.text}", termin) for o in seznam]
        else:
            kody = ", ".join(o.kod for o in seznam[:12]) + (" …" if len(seznam) > 12 else "")
            out.append((seznam, osoba, f"{len(seznam)} opatření zatím neposouzeno ({kody})", termin))
    for u in Ukol.objects.filter(firma=firma, stav__in=[Ukol.Stav.OTEVRENY, Ukol.Stav.KONTROLA]) \
            .select_related("odpovedna"):
        if ma_upomenout(u.termin, u.upomenuto, dnes):
            out.append(([u], u.odpovedna, f"Úkol: {u.nazev} ({u.get_stav_display().lower()})", u.termin))
    for r in Riziko.objects.filter(firma=firma).exclude(stav=Riziko.Stav.OSETRENO).select_related("vlastnik"):
        if ma_upomenout(r.termin, r.upomenuto, dnes):
            out.append(([r], r.vlastnik, f"Riziko ({r.uroven_text}): {r.nazev}", r.termin))
    for s in Skoleni.objects.filter(firma=firma, pristi__isnull=False):
        novejsi = Skoleni.objects.filter(firma=firma, typ=s.typ, datum__gt=s.datum).exists()
        if not novejsi and ma_upomenout(s.pristi, s.upomenuto, dnes):
            out.append(([s], None, f"Školení ({s.get_typ_display()}): {s.tema}", s.pristi))
    for d in Dodavatel.objects.filter(firma=firma, revize__isnull=False):
        if ma_upomenout(d.revize, d.upomenuto, dnes):
            out.append(([d], None, f"Revize dodavatele: {d.nazev}", d.revize))
    for d in Dokument.objects.filter(firma=firma, revize__isnull=False):
        if ma_upomenout(d.revize, d.upomenuto, dnes):
            out.append(([d], None, f"Revize dokumentu: {d.nazev}", d.revize))
    return out


def _radek(text, termin, dnes):
    zbyva = (termin - dnes).days
    kdy = "DNES" if zbyva == 0 else f"PO TERMÍNU ({-zbyva} dní)" if zbyva < 0 else f"za {zbyva} dní"
    return f"• {termin:%d.%m.%Y} ({kdy}) – {text}"


def _poslat(firma, komu, kopie, predmet, text):
    if not komu and not kopie:
        return False
    EmailMessage(subject=predmet, body=text,
                 from_email=formataddr((f"{firma.nazev} – office", settings.DEFAULT_FROM_EMAIL)),
                 to=komu or kopie, cc=[k for k in kopie if k not in komu] if komu else None).send()
    return True


def spust(firma, dnes=None, url="https://office.rudolf.cz/kyber/", nasucho=False) -> list[str]:
    dnes = dnes or timezone.localdate()
    nast = Nastaveni.pro(firma)
    zaznam = []
    if not nast.upominky:
        return zaznam
    kopie = nast.kopie_seznam
    poverena = firma_poverena_email(firma)

    skupiny = defaultdict(list)
    for objekty, osoba, text, termin in _polozky(firma, dnes):
        email = (osoba.email if osoba and osoba.email else "") or poverena
        skupiny[email].append((objekty, text, termin))
    for email, polozky in skupiny.items():
        polozky.sort(key=lambda p: p[2])
        telo = (f"Dobrý den,\n\nv modulu Kyberbezpečnost ({firma.nazev}) se blíží nebo uplynuly tyto termíny:\n\n"
                + "\n".join(_radek(t, d, dnes) for _, t, d in polozky)
                + f"\n\nPřehled: {url}\n\n-- \noffice.rudolf.cz – automatická upomínka")
        predmet = f"[Kyberbezpečnost] {len(polozky)}× termín – {firma.nazev}"
        if not nasucho:
            _poslat(firma, [email] if email else [], kopie, predmet, telo)
            for objekty, _, _ in polozky:
                type(objekty[0]).objects.filter(pk__in=[o.pk for o in objekty]).update(upomenuto=dnes)
        zaznam.append(f"{email or '(jen kopie)'}: {len(polozky)} položek")

    if dnes.weekday() == 0 and (kopie or poverena):
        telo = tydenni_souhrn(firma, dnes, url)
        if telo:
            if not nasucho:
                _poslat(firma, [poverena] if poverena else [], kopie,
                        f"[Kyberbezpečnost] týdenní souhrn – {firma.nazev}", telo)
            zaznam.append("týdenní souhrn")

    for i in Incident.objects.filter(firma=firma).exclude(stav=Incident.Stav.UZAVRENO):
        lh = i.nejblizsi_lhuta
        if lh and lh[1] and lh[1].date() <= dnes:
            zaznam.append(f"INCIDENT {i.nazev}: {lh[0]} do {lh[1]:%d.%m. %H:%M}")
    return zaznam


def firma_poverena_email(firma):
    from .models import Osoba
    o = Osoba.objects.filter(firma=firma, poverena=True, aktivni=True).exclude(email="").first()
    return o.email if o else ""


def tydenni_souhrn(firma, dnes, url):
    from .sluzby import statistika
    st = statistika(firma)
    if not st["celkem"]:
        return ""
    reg = Registrace.objects.filter(firma=firma).first()
    radky = [f"Kyberbezpečnost – {firma.nazev}, stav k {dnes:%d.%m.%Y}", ""]
    if reg and reg.termin_opatreni:
        zbyva = (reg.termin_opatreni - dnes).days
        radky.append(f"Lhůta pro zavedení opatření a hlášení incidentů: {reg.termin_opatreni:%d.%m.%Y}"
                     + (f" (zbývá {zbyva} dní)" if zbyva >= 0 else " (UPLYNULA)"))
    radky += [
        f"Opatření: {st['celkem']} celkem – zavedeno {st['zavedeno']}, bude zavedeno {st['plan']}, "
        f"nezavedeno s odůvodněním {st['nezavedeno']}, neposouzeno {st['neposouzeno']}.",
        f"Hotovo: {st['procent']} %.",
    ]
    if st["problemy"]:
        radky += ["", "K vyřešení:"] + [f"• {o.kod}: {o.problem}" for o in st["problemy"][:20]]
    ukoly = Ukol.objects.filter(firma=firma, stav__in=[Ukol.Stav.OTEVRENY, Ukol.Stav.KONTROLA]).order_by("termin")
    if ukoly:
        radky += ["", "Otevřené úkoly:"] + [
            f"• {u.termin:%d.%m.%Y} – {u.nazev} ({u.get_stav_display()})" if u.termin else f"• {u.nazev}"
            for u in ukoly[:15]]
    radky += ["", url]
    return "\n".join(radky)


def upozornit_na_incident(i: Incident, url):
    """Okamžitý e-mail při významném incidentu – lhůty v hodinách nesmí čekat na denní běh."""
    nast = Nastaveni.pro(i.firma)
    komu = [e for e in [i.resitel.email if i.resitel_id else "", firma_poverena_email(i.firma)] if e]
    radky = [f"Incident „{i.nazev}“ byl vyhodnocen jako VÝZNAMNÝ – hlásí se Národnímu CERT přes Portál NÚKIB.", ""]
    for krok, do, hotovo in i.lhuty:
        if do:
            radky.append(f"• {krok}: do {timezone.localtime(do):%d.%m.%Y %H:%M}" + (" – hotovo" if hotovo else ""))
    radky += ["", "Portál: https://portal.nukib.gov.cz/  (náhradně e-mail / datová schránka NÚKIB zzfnkp3)", url]
    try:
        _poslat(i.firma, komu, nast.kopie_seznam, f"[INCIDENT] {i.nazev} – hlásit do 24 h", "\n".join(radky))
    except Exception:
        log.exception("Upozornění na incident se nepodařilo odeslat")
