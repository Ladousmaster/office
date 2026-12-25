import logging
from datetime import timedelta

from django.contrib import messages
from django.db import transaction
from django.db.models import Q, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.decorators.clickjacking import xframe_options_sameorigin

from core.pristup import modul_vyzadovan

from . import ares, sablony, sluzby
from .forms import (CiselnaRadaForm, FakturacniUdajeForm, FakturaForm, OdberatelForm, OdeslatForm,
                    PolozkaFormSet, UhrazenoForm)
from .models import CiselnaRada, FakturacniUdaje, Faktura, Odberatel

log = logging.getLogger(__name__)
M = "faktury"


def _faktura(request, pk):
    return get_object_or_404(Faktura.objects.select_related("odberatel", "rada"), pk=pk, firma=request.firma)


def _udaje(firma):
    return FakturacniUdaje.objects.filter(firma=firma).first()


# --- seznam a detail ---------------------------------------------------------------
@modul_vyzadovan(M)
def seznam(request):
    qs = Faktura.objects.filter(firma=request.firma).select_related("odberatel")
    stav = request.GET.get("stav", "")
    rok = request.GET.get("rok", "")
    hledat = request.GET.get("q", "").strip()
    dnes = timezone.localdate()
    if stav == "neuhrazene":
        qs = qs.filter(stav__in=Faktura.NEUHRAZENE)
    elif stav == "po_splatnosti":
        qs = qs.filter(stav__in=Faktura.NEUHRAZENE, datum_splatnosti__lt=dnes)
    elif stav in Faktura.Stav.values:
        qs = qs.filter(stav=stav)
    if rok.isdigit():
        qs = qs.filter(datum_vystaveni__year=int(rok))
    if hledat:
        qs = qs.filter(Q(cislo__icontains=hledat) | Q(odberatel__nazev__icontains=hledat) |
                       Q(zakazka__icontains=hledat) | Q(variabilni_symbol=hledat))
    roky = Faktura.objects.filter(firma=request.firma).dates("datum_vystaveni", "year", order="DESC")
    return render(request, "faktury/seznam.html", {
        "faktury": qs[:500], "stav": stav, "rok": rok, "q": hledat, "roky": [d.year for d in roky],
        "soucet": qs.exclude(stav__in=[Faktura.Stav.KONCEPT, Faktura.Stav.STORNO]).aggregate(
            bez=Sum("celkem_bez_dph"), s=Sum("celkem")),
        "stavy": Faktura.Stav.choices, "udaje": _udaje(request.firma),
    })


@modul_vyzadovan(M)
def detail(request, pk):
    f = _faktura(request, pk)
    return render(request, "faktury/detail.html", {
        "f": f, "polozky": f.polozky.all(), "rozpis": f.rozpis_dph(), "platce": f.platce(),
        "uhrazeno_form": UhrazenoForm(initial={"uhrazeno": timezone.localdate()}),
    })


@xframe_options_sameorigin
@modul_vyzadovan(M)
def pdf(request, pk):
    f = _faktura(request, pk)
    obsah = sluzby.pdf_bytes(f)
    nazev = f"Faktura_{f.cislo or 'koncept-' + str(f.pk)}.pdf"
    r = HttpResponse(obsah, content_type="application/pdf")
    r["Content-Disposition"] = f'{"attachment" if request.GET.get("stahnout") else "inline"}; filename="{nazev}"'
    return r


# --- vytvoření a úprava ----------------------------------------------------------------
def _uloz(request, form, formset):
    with transaction.atomic():
        f = form.save(commit=False)
        f.firma = request.firma
        if not f.pk:
            f.vytvoril = request.user
        if not f.platce():
            f.prenesena_dph = False
            f.duzp = f.datum_vystaveni
        f.save()
        formset.instance = f
        polozky = formset.save(commit=False)
        for o in formset.deleted_objects:
            o.delete()
        for i, p in enumerate(polozky):
            if not f.platce():
                p.sazba_dph = 0
            p.save()
        # pořadí podle pořadí formulářů
        for i, frm in enumerate(formset.ordered_forms if formset.can_order else formset.forms):
            if frm.instance.pk and frm not in formset.deleted_forms:
                type(frm.instance).objects.filter(pk=frm.instance.pk).update(poradi=i)
        f.prepocitej()
    return f


@modul_vyzadovan(M, zapis=True)
def nova(request):
    udaje = _udaje(request.firma)
    if udaje is None:
        messages.info(request, "Nejdřív vyplňte fakturační údaje firmy.")
        return redirect("faktury:nastaveni")
    rada = CiselnaRada.objects.filter(firma=request.firma).order_by("-vychozi").first()
    if rada is None:
        rada = CiselnaRada.objects.create(firma=request.firma)
    dnes = timezone.localdate()
    initial = {"rada": rada, "datum_vystaveni": dnes, "duzp": dnes,
               "datum_splatnosti": dnes + timedelta(days=udaje.splatnost_dni)}
    if request.GET.get("odberatel"):
        o = Odberatel.objects.filter(firma=request.firma, pk=request.GET["odberatel"]).first()
        if o:
            initial["odberatel"] = o
            if o.splatnost_dni:
                initial["datum_splatnosti"] = dnes + timedelta(days=o.splatnost_dni)
    instance = Faktura(firma=request.firma)
    if request.method == "POST":
        form = FakturaForm(request.POST, instance=instance, firma=request.firma, platce=udaje.platce_dph)
        formset = PolozkaFormSet(request.POST, instance=instance, prefix="pol")
        if form.is_valid() and formset.is_valid():
            f = _uloz(request, form, formset)
            messages.success(request, "Koncept faktury uložen.")
            return redirect("faktury:detail", f.pk)
        log.warning("Nová faktura neuložena: %s | %s | %s", form.errors.as_json(), formset.non_form_errors(), formset.errors)
    else:
        form = FakturaForm(instance=instance, initial=initial, firma=request.firma, platce=udaje.platce_dph)
        formset = PolozkaFormSet(instance=instance, prefix="pol")
    from .models import SablonaFaktury
    sablony_firmy = SablonaFaktury.objects.filter(firma=request.firma, aktivni=True).select_related("odberatel")
    return render(request, "faktury/formular.html", {"form": form, "formset": formset, "platce": udaje.platce_dph,
                                                     "sablony": sablony_firmy,
                                                     "nova": True})


@modul_vyzadovan(M, zapis=True)
def upravit(request, pk):
    f = _faktura(request, pk)
    if not f.lze_upravit:
        messages.error(request, "Uhrazenou ani stornovanou fakturu nelze měnit. Vytvořte kopii nebo opravný doklad.")
        return redirect("faktury:detail", f.pk)
    platce = f.platce()
    if request.method == "POST":
        form = FakturaForm(request.POST, instance=f, firma=request.firma, platce=platce)
        formset = PolozkaFormSet(request.POST, instance=f, prefix="pol")
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                f = _uloz(request, form, formset)
                if f.stav != f.Stav.KONCEPT:
                    sluzby.pregeneruj(f)
            if f.stav == f.Stav.KONCEPT:
                messages.success(request, "Koncept uložen.")
            elif f.stav == f.Stav.ODESLANA:
                messages.warning(request, f"Faktura {f.cislo} upravena a PDF přegenerováno. Zákazník má původní "
                                          "verzi – pošlete mu opravenou znovu.")
            else:
                messages.success(request, f"Faktura {f.cislo} upravena, PDF přegenerováno.")
            return redirect("faktury:detail", f.pk)
        log.warning("Koncept %s neuložen: %s | %s | %s", f.pk, form.errors.as_json(), formset.non_form_errors(), formset.errors)
    else:
        form = FakturaForm(instance=f, firma=request.firma, platce=platce)
        formset = PolozkaFormSet(instance=f, prefix="pol")
    return render(request, "faktury/formular.html", {"form": form, "formset": formset, "platce": platce, "f": f})


# --- akce ----------------------------------------------------------------------------
@require_POST
@modul_vyzadovan(M, zapis=True)
def vystavit(request, pk):
    f = _faktura(request, pk)
    try:
        f = sluzby.vystavit(f.pk)
        messages.success(request, f"Faktura {f.cislo} vystavena.")
    except sluzby.ChybaFaktury as e:
        messages.error(request, str(e))
    return redirect("faktury:detail", f.pk)


@modul_vyzadovan(M, zapis=True)
def odeslat(request, pk):
    f = _faktura(request, pk)
    if f.stav in (Faktura.Stav.KONCEPT, Faktura.Stav.STORNO):
        messages.error(request, "Odeslat lze jen vystavenou fakturu.")
        return redirect("faktury:detail", f.pk)
    if request.method == "POST":
        form = OdeslatForm(request.POST)
        if form.is_valid():
            try:
                sluzby.odeslat(f, form.cleaned_data["komu"], form.cleaned_data["predmet"],
                               form.cleaned_data["text"], form.cleaned_data["kopie_sobe"])
                messages.success(request, f"Faktura odeslána na {', '.join(form.cleaned_data['komu'])}.")
                return redirect("faktury:detail", f.pk)
            except Exception as e:  # SMTP chyby zobrazit uživateli, nic se neztratí
                messages.error(request, f"Odeslání selhalo: {e}")
    else:
        predmet, text = sluzby.vychozi_email(f)
        form = OdeslatForm(initial={"komu": f.odberatel.email, "predmet": predmet, "text": text})
    return render(request, "faktury/odeslat.html", {"f": f, "form": form})


@require_POST
@modul_vyzadovan(M, zapis=True)
def uhrazeno(request, pk):
    f = _faktura(request, pk)
    form = UhrazenoForm(request.POST)
    if f.stav in Faktura.NEUHRAZENE and form.is_valid():
        f.uhrazeno = form.cleaned_data["uhrazeno"]
        f.stav = Faktura.Stav.UHRAZENA
        f.save(update_fields=["uhrazeno", "stav", "zmeneno"])
        messages.success(request, "Faktura označena jako uhrazená.")
    elif f.stav == Faktura.Stav.UHRAZENA and request.POST.get("zrusit"):
        f.uhrazeno = None
        f.stav = Faktura.Stav.ODESLANA if f.odeslano else Faktura.Stav.VYSTAVENA
        f.save(update_fields=["uhrazeno", "stav", "zmeneno"])
        messages.info(request, "Úhrada zrušena.")
    return redirect("faktury:detail", f.pk)


@require_POST
@modul_vyzadovan(M, zapis=True)
def storno(request, pk):
    f = _faktura(request, pk)
    if f.stav in Faktura.NEUHRAZENE:
        f.stav = Faktura.Stav.STORNO
        f.save(update_fields=["stav", "zmeneno"])
        messages.warning(request, f"Faktura {f.cislo} stornována. Číslo zůstává v řadě obsazené.")
    return redirect("faktury:detail", f.pk)


@require_POST
@modul_vyzadovan(M, zapis=True)
def smazat(request, pk):
    f = _faktura(request, pk)
    if f.stav != Faktura.Stav.KONCEPT:
        messages.error(request, "Smazat lze jen koncept.")
        return redirect("faktury:detail", f.pk)
    f.delete()
    messages.success(request, "Koncept smazán.")
    return redirect("faktury:seznam")


@require_POST
@modul_vyzadovan(M, zapis=True)
def kopie(request, pk):
    nova = sluzby.kopie(_faktura(request, pk), request.user)
    messages.success(request, "Vytvořen nový koncept podle faktury.")
    return redirect("faktury:upravit", nova.pk)


# --- šablony --------------------------------------------------------------------------
@require_POST
@modul_vyzadovan(M, zapis=True)
def sablona_ze_faktury(request, pk):
    f = _faktura(request, pk)
    nazev = (request.POST.get("nazev") or "").strip() or f.odberatel.nazev
    s, nova = sablony.ze_faktury(f, nazev, request.user)
    messages.success(request, f"Šablona „{s.nazev}“ {'vytvořena' if nova else 'přepsána podle této faktury'}.")
    return redirect("faktury:sablona", s.pk)


@modul_vyzadovan(M)
def sablony_seznam(request):
    from .models import SablonaFaktury
    qs = SablonaFaktury.objects.filter(firma=request.firma).select_related("odberatel")
    return render(request, "faktury/sablony.html", {"sablony": qs, "promenne": sablony.PROMENNE})


@modul_vyzadovan(M, zapis=True)
def sablona(request, pk):
    from .forms import SablonaForm
    from .models import SablonaFaktury
    s = get_object_or_404(SablonaFaktury, pk=pk, firma=request.firma)
    form = SablonaForm(request.POST or None, instance=s, firma=request.firma)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Šablona uložena.")
        return redirect("faktury:sablony")
    ukazka = {k: v for k, v in sablony.promenne(timezone.localdate()).items()}
    return render(request, "faktury/sablona.html", {"s": s, "form": form, "promenne": sablony.PROMENNE, "ukazka": ukazka})


@require_POST
@modul_vyzadovan(M, zapis=True)
def sablona_faktura(request, pk):
    from .models import SablonaFaktury
    s = get_object_or_404(SablonaFaktury, pk=pk, firma=request.firma)
    if _udaje(request.firma) is None:
        messages.info(request, "Nejdřív vyplňte fakturační údaje firmy.")
        return redirect("faktury:nastaveni")
    f = sablony.nova_faktura(s, request.user)
    messages.success(request, f"Koncept vytvořen ze šablony „{s.nazev}“ – zkontrolujte a vystavte.")
    return redirect("faktury:upravit", f.pk)


@require_POST
@modul_vyzadovan(M, zapis=True)
def sablona_smazat(request, pk):
    from .models import SablonaFaktury
    s = get_object_or_404(SablonaFaktury, pk=pk, firma=request.firma)
    s.delete()
    messages.info(request, f"Šablona „{s.nazev}“ smazána.")
    return redirect("faktury:sablony")


# --- odběratelé ----------------------------------------------------------------------
@modul_vyzadovan(M, zapis=True)
def odberatele_abra(request):
    """Načte adresář z ABRA Flexi (odběratelé + kopie pro kontrolu přijatých faktur)."""
    if request.method != "POST":
        return redirect("faktury:odberatele")
    if not request.firma.flexi_kod:
        messages.error(request, "Firma nemá nastavený kód ABRA Flexi.")
        return redirect("faktury:odberatele")
    from flexi.adresar import synchronizuj
    from flexi.client import FlexiError
    try:
        s = synchronizuj(request.firma)
    except FlexiError as e:
        messages.error(request, f"Načtení z ABRY se nepovedlo: {e}")
        return redirect("faktury:odberatele")
    messages.success(request, f"Načteno z ABRY: {s['adres']} adres, {s['uctu']} účtů; odběratelé "
                              f"{s['odberatelu_novych']} nových, {s['odberatelu_aktualizovanych']} aktualizováno.")
    if s["preskoceno"]:
        messages.warning(request, "Přeskočeno: " + "; ".join(s["preskoceno"][:5]))
    return redirect("faktury:odberatele")


@modul_vyzadovan(M)
def odberatele(request):
    qs = Odberatel.objects.filter(firma=request.firma).annotate(obrat=Sum(
        "faktury__celkem_bez_dph", filter=~Q(faktury__stav__in=[Faktura.Stav.KONCEPT, Faktura.Stav.STORNO])))
    hledat = request.GET.get("q", "").strip()
    if hledat:
        qs = qs.filter(Q(nazev__icontains=hledat) | Q(ico=hledat) | Q(mesto__icontains=hledat))
    return render(request, "faktury/odberatele.html", {"odberatele": qs, "q": hledat})


@modul_vyzadovan(M, zapis=True)
def odberatel(request, pk=None):
    o = get_object_or_404(Odberatel, pk=pk, firma=request.firma) if pk else Odberatel(firma=request.firma)
    if request.method == "POST":
        form = OdberatelForm(request.POST, instance=o, firma=request.firma)
        if form.is_valid():
            o = form.save(commit=False)
            o.firma = request.firma
            o.save()
            messages.success(request, f"Odběratel {o} uložen.")
            if request.GET.get("pak") == "faktura":
                return redirect(f"/faktury/nova/?odberatel={o.pk}")
            return redirect("faktury:odberatele")
    else:
        form = OdberatelForm(instance=o, firma=request.firma)
    return render(request, "faktury/odberatel.html", {"form": form, "o": o})


@modul_vyzadovan(M)
def ares_json(request):
    try:
        return JsonResponse({"ok": True, **ares.nacti(request.GET.get("ico", ""))})
    except ares.AresChyba as e:
        return JsonResponse({"ok": False, "chyba": str(e)}, status=400)


# --- nastavení -----------------------------------------------------------------------
@modul_vyzadovan(M, zapis=True)
def nastaveni(request):
    udaje = _udaje(request.firma) or FakturacniUdaje(firma=request.firma, nazev=request.firma.nazev,
                                                       ico=request.firma.ico, dic=request.firma.dic)
    rada = CiselnaRada.objects.filter(firma=request.firma).order_by("-vychozi").first() \
        or CiselnaRada(firma=request.firma)
    if request.method == "POST":
        form = FakturacniUdajeForm(request.POST, request.FILES, instance=udaje, prefix="u")
        rform = CiselnaRadaForm(request.POST, instance=rada, prefix="r")
        if form.is_valid() and rform.is_valid():
            u = form.save(commit=False)
            u.firma = request.firma
            u.save()
            r = rform.save(commit=False)
            r.firma = request.firma
            r.save()
            pristi = rform.cleaned_data.get("pristi_cislo")
            if pristi:
                rok = timezone.localdate().year
                cislo = r.formatuj(rok, pristi)
                if Faktura.objects.filter(firma=request.firma, cislo=cislo).exists():
                    messages.error(request, f"Číslo {cislo} už má vystavená faktura – příští číslo nezměněno.")
                    return redirect("faktury:nastaveni")
                sluzby.nastav_pristi_cislo(r, rok, pristi)
                messages.info(request, f"Příští faktura dostane číslo {cislo}.")
            messages.success(request, "Nastavení uloženo.")
            return redirect("faktury:nastaveni")
    else:
        form = FakturacniUdajeForm(instance=udaje, prefix="u")
        rform = CiselnaRadaForm(instance=rada, prefix="r")
    ukazka = ""
    try:
        ukazka = rada.formatuj(timezone.localdate().year, (rada.roky.order_by("-rok").first().posledni + 1)
                               if rada.pk and rada.roky.exists() else 1)
    except Exception:
        pass
    return render(request, "faktury/nastaveni.html", {"form": form, "rform": rform, "ukazka": ukazka})


# --- přehled vydaných faktur z ABRY (jen čtení) --------------------------------------
STAVY_ABRA = [("neuhrazene", "Neuhrazené"), ("po_splatnosti", "Po splatnosti"), ("uhrazena", "Uhrazené"),
              ("storno", "Storno")]


@modul_vyzadovan(M)
def abra(request):
    from datetime import date
    from flexi import vydane
    from flexi.client import FlexiError
    if not request.firma.flexi_kod:
        messages.error(request, "Firma nemá nastavený kód ABRA Flexi.")
        return redirect("faktury:seznam")
    dnes = timezone.localdate()
    obdobi = request.GET.get("obdobi", "12m")
    if obdobi.isdigit() and 2000 < int(obdobi) <= dnes.year:
        od, do = date(int(obdobi), 1, 1), date(int(obdobi), 12, 31)
    else:
        obdobi = "12m"
        # posledních 12 měsíců včetně aktuálního: např. 25. 12. 2026 → od 1. 1. 2026
        m = dnes.month - 11
        od = date(dnes.year, m, 1) if m >= 1 else date(dnes.year - 1, m + 12, 1)
        do = dnes
    chyba, faktury = "", []
    try:
        faktury = vydane.nacti(request.firma, od, do, obnovit=bool(request.GET.get("obnovit")))
    except FlexiError as e:
        chyba = str(e)
    souhrn = vydane.souhrny(faktury)

    stav = request.GET.get("stav", "")
    q = request.GET.get("q", "").strip().lower()
    vyber = faktury
    if stav == "neuhrazene":
        vyber = [f for f in vyber if f["stav"] in ("neuhrazena", "po_splatnosti", "castecne")]
    elif stav in dict(STAVY_ABRA):
        vyber = [f for f in vyber if f["stav"] == stav]
    if q:
        vyber = [f for f in vyber if q in f"{f['cislo']} {f['odberatel']} {f['zakazka']} {f['vs']} "
                                         f"{f['popis']} {f['objednavka']} {f['ico']}".lower()]
    return render(request, "faktury/abra.html", {
        "faktury": vyber, "souhrn": souhrn, "vyber_souhrn": vydane.souhrny(vyber) if (stav or q) else None,
        "od": od, "do": do, "obdobi": obdobi, "roky": list(range(dnes.year, dnes.year - 5, -1)),
        "stav": stav, "q": request.GET.get("q", ""), "stavy": STAVY_ABRA, "chyba": chyba,
    })


@xframe_options_sameorigin
@modul_vyzadovan(M)
def abra_pdf(request, flexi_id):
    from flexi import vydane
    from flexi.client import FlexiError
    try:
        obsah = vydane.pdf(request.firma, str(flexi_id))
    except (FlexiError, ValueError) as e:
        messages.error(request, f"PDF z ABRY se nepodařilo načíst: {e}")
        return redirect("faktury:abra")
    cislo = "".join(c for c in request.GET.get("cislo", str(flexi_id)).replace("/", "-") if c.isalnum() or c in "-_")
    r = HttpResponse(obsah, content_type="application/pdf")
    r["Content-Disposition"] = f'{"attachment" if request.GET.get("stahnout") else "inline"}; filename="Faktura_{cislo}.pdf"'
    return r
