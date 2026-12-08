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

from . import ares, sluzby
from .forms import (CiselnaRadaForm, FakturacniUdajeForm, FakturaForm, OdberatelForm, OdeslatForm,
                    PolozkaFormSet, UhrazenoForm)
from .models import CiselnaRada, FakturacniUdaje, Faktura, Odberatel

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
    else:
        form = FakturaForm(instance=instance, initial=initial, firma=request.firma, platce=udaje.platce_dph)
        formset = PolozkaFormSet(instance=instance, prefix="pol")
    return render(request, "faktury/formular.html", {"form": form, "formset": formset, "platce": udaje.platce_dph,
                                                     "nova": True})


@modul_vyzadovan(M, zapis=True)
def upravit(request, pk):
    f = _faktura(request, pk)
    if not f.upravitelna:
        messages.error(request, "Vystavenou fakturu nelze měnit. Vytvořte kopii nebo opravný doklad.")
        return redirect("faktury:detail", f.pk)
    platce = f.platce()
    if request.method == "POST":
        form = FakturaForm(request.POST, instance=f, firma=request.firma, platce=platce)
        formset = PolozkaFormSet(request.POST, instance=f, prefix="pol")
        if form.is_valid() and formset.is_valid():
            _uloz(request, form, formset)
            messages.success(request, "Koncept uložen.")
            return redirect("faktury:detail", f.pk)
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


# --- odběratelé ----------------------------------------------------------------------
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
