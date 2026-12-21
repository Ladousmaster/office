from datetime import date
from urllib.parse import urlsplit

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.urls import Resolver404, resolve
from django.utils.http import url_has_allowed_host_and_scheme

from .middleware import nastav_aktivni_firmu
from .moduly import MODULY


@login_required
def prehled(request):
    """Úvodní obrazovka po přihlášení."""
    firma = request.firma
    ctx = {"dnes": date.today(), "moduly": [], "faktury": None, "prijate": None}
    if firma is None:
        return render(request, "core/prehled.html", ctx)

    ctx["moduly"] = [m for m in MODULY.values() if firma.ma_modul(m.kod) or not m.dostupny]

    if firma.ma_modul("faktury"):
        from faktury.models import Faktura
        qs = Faktura.objects.filter(firma=firma)
        neuhrazene = qs.filter(stav__in=Faktura.NEUHRAZENE)
        ctx["faktury"] = {
            "koncepty": qs.filter(stav=Faktura.Stav.KONCEPT).count(),
            "neuhrazeno": neuhrazene.aggregate(n=Count("id"), s=Sum("celkem")),
            "po_splatnosti": neuhrazene.filter(datum_splatnosti__lt=date.today())
                                       .aggregate(n=Count("id"), s=Sum("celkem")),
            "letos": qs.filter(datum_vystaveni__year=date.today().year)
                       .exclude(stav__in=[Faktura.Stav.KONCEPT, Faktura.Stav.STORNO])
                       .aggregate(n=Count("id"), s=Sum("celkem_bez_dph")),
            "posledni": qs.select_related("odberatel").order_by("-vytvoreno")[:6],
        }

    if firma.ma_modul("ingest"):
        from ingest.models import PrijataZprava, PrijatyDoklad
        z = PrijataZprava.objects.filter(firma=firma)
        dk = PrijatyDoklad.objects.filter(firma=firma)
        ctx["prijate"] = {
            "ke_kontrole": dk.filter(stav=PrijatyDoklad.Stav.KE_KONTROLE).count(),
            "k_zapisu": dk.filter(stav__in=[PrijatyDoklad.Stav.SCHVALENO, PrijatyDoklad.Stav.CHYBA]).count(),
            "ceka": z.filter(stav=PrijataZprava.Stav.PRIJATO).count(),
            "nezarazeno": PrijataZprava.objects.filter(stav=PrijataZprava.Stav.NEZARAZENO).count()
            if request.user.is_superuser else 0,
            "tento_mesic": z.filter(prijato__year=date.today().year, prijato__month=date.today().month).count(),
        }
    return render(request, "core/prehled.html", ctx)


@login_required
def prepni_firmu(request):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    nastav_aktivni_firmu(request, request.POST.get("firma"))
    dalsi = request.POST.get("next") or "/"
    if not url_has_allowed_host_and_scheme(dalsi, allowed_hosts={request.get_host()},
                                           require_https=request.is_secure()):
        dalsi = "/"
    # Detail faktury/dokladu patří předchozí firmě → vrátit se na seznam modulu, ne na konkrétní záznam.
    try:
        ns = resolve(urlsplit(dalsi).path).namespace
    except Resolver404:
        ns = ""
    if ns in ("faktury", "ingest", "zakazky"):
        return redirect(f"{ns}:seznam")
    if ns == "kyber":
        return redirect("kyber:prehled")
    return redirect(dalsi)
