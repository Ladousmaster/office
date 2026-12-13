from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.pristup import modul_vyzadovan

from . import sluzby
from .forms import ZakazkaForm
from .models import Zakazka

M = "zakazky"


def _zakazka(request, pk):
    return get_object_or_404(Zakazka.objects.select_related("odberatel"), pk=pk, firma=request.firma)


@modul_vyzadovan(M)
def seznam(request):
    qs = Zakazka.objects.filter(firma=request.firma).select_related("odberatel")
    stav = request.GET.get("stav", "otevrene" if "stav" not in request.GET else "")
    if stav == "otevrene":
        qs = qs.filter(stav__in=Zakazka.OTEVRENE)
    elif stav in Zakazka.Stav.values:
        qs = qs.filter(stav=stav)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(kod__icontains=q) | Q(nazev__icontains=q) | Q(odberatel__nazev__icontains=q))
    radky = [(z, sluzby.bilance(z)) for z in qs[:200]]
    soucet = {"prijmy": sum(b.prijmy for _, b in radky), "naklady": sum(b.naklady for _, b in radky)}
    soucet["zisk"] = soucet["prijmy"] - soucet["naklady"]
    return render(request, "zakazky/seznam.html", {"radky": radky, "stav": stav, "q": q,
                                                   "stavy": Zakazka.Stav.choices, "soucet": soucet})


@modul_vyzadovan(M)
def detail(request, pk):
    from faktury.models import Faktura
    from ingest.models import PrijatyDoklad
    z = _zakazka(request, pk)
    vydane = Faktura.objects.filter(evid_zakazka=z).select_related("odberatel").order_by("-datum_vystaveni")
    prijate = PrijatyDoklad.objects.filter(evid_zakazka=z).order_by("-datum_vystaveni", "-pk")
    volne_prijate = (PrijatyDoklad.objects.filter(firma=request.firma, evid_zakazka__isnull=True)
                     .exclude(stav=PrijatyDoklad.Stav.ZAMITNUTO).order_by("-vytvoreno")[:150])
    volne_vydane = (Faktura.objects.filter(firma=request.firma, evid_zakazka__isnull=True)
                    .exclude(stav=Faktura.Stav.STORNO).select_related("odberatel").order_by("-vytvoreno")[:150])
    return render(request, "zakazky/detail.html", {
        "z": z, "b": sluzby.bilance(z), "vydane": vydane, "prijate": prijate,
        "volne_prijate": volne_prijate, "volne_vydane": volne_vydane,
    })


@modul_vyzadovan(M, zapis=True)
def nova(request):
    form = ZakazkaForm(request.POST or None, firma=request.firma,
                       initial={"kod": sluzby.navrh_kodu(request.firma)})
    if request.method == "POST" and form.is_valid():
        z = form.save(commit=False)
        z.firma, z.vytvoril = request.firma, request.user
        z.save()
        messages.success(request, f"Zakázka {z.kod} založena.")
        return redirect("zakazky:detail", z.pk)
    return render(request, "zakazky/formular.html", {"form": form, "nova": True})


@modul_vyzadovan(M, zapis=True)
def upravit(request, pk):
    z = _zakazka(request, pk)
    form = ZakazkaForm(request.POST or None, instance=z, firma=request.firma)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Zakázka uložena.")
        return redirect("zakazky:detail", z.pk)
    return render(request, "zakazky/formular.html", {"form": form, "z": z})


@require_POST
@modul_vyzadovan(M, zapis=True)
def priradit(request, pk):
    """Přiřazení / odebrání dokladu: druh=prijaty|vydany, doklad=<pk>, akce=pridat|odebrat."""
    from faktury.models import Faktura
    from ingest.models import PrijatyDoklad
    z = _zakazka(request, pk)
    druh, akce = request.POST.get("druh"), request.POST.get("akce", "pridat")
    model = {"prijaty": PrijatyDoklad, "vydany": Faktura}.get(druh)
    try:
        doklad_pk = int(request.POST.get("doklad") or 0)
    except ValueError:
        doklad_pk = 0
    if not model or not doklad_pk:
        messages.error(request, "Vyberte doklad.")
        return redirect("zakazky:detail", z.pk)
    d = get_object_or_404(model, pk=doklad_pk, firma=request.firma)
    if akce == "odebrat":
        if d.evid_zakazka_id == z.pk:
            d.evid_zakazka = None
            d.save(update_fields=["evid_zakazka"])
            messages.info(request, "Doklad odebrán ze zakázky.")
    else:
        d.evid_zakazka = z
        pole = ["evid_zakazka"]
        if druh == "prijaty" and z.flexi_kod and d.upravitelny and not d.zakazka:
            d.zakazka = z.flexi_kod          # při zápisu do ABRY půjde i kód zakázky
            pole.append("zakazka")
        d.save(update_fields=pole)
        messages.success(request, "Doklad přiřazen k zakázce.")
    return redirect("zakazky:detail", z.pk)


@require_POST
@modul_vyzadovan(M, zapis=True)
def nacist_abra(request):
    if not request.firma.flexi_kod:
        messages.error(request, "Firma nemá nastavené spojení s ABRA Flexi.")
        return redirect("zakazky:seznam")
    from flexi.adresar import synchronizuj as sync_adresar
    from flexi.client import FlexiError

    from .abra import synchronizuj
    try:
        sync_adresar(request.firma)          # nejdřív odběratelé, ať se zakázky spárují se zákazníky
        s = synchronizuj(request.firma)
    except FlexiError as e:
        messages.error(request, f"Načtení z ABRY se nepovedlo: {e}")
        return redirect("zakazky:seznam")
    messages.success(request, f"Zakázky z ABRY: {s['nove']} nových, {s['aktualizovane']} aktualizováno.")
    return redirect("zakazky:seznam")
