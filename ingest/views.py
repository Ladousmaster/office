"""-K1 Přijaté faktury – prohlížení přijatých e-mailů a příloh v aplikaci (ne v adminu)."""
import mimetypes

from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.clickjacking import xframe_options_sameorigin

from core.pristup import modul_vyzadovan

from .models import Priloha, PrijataZprava


def _zpravy(request):
    """Zprávy aktivní firmy; superuser navíc vidí nezařazené (bez firmy)."""
    q = Q(firma=request.firma)
    if request.user.is_superuser:
        q |= Q(firma__isnull=True)
    return PrijataZprava.objects.filter(q)


@modul_vyzadovan("ingest")
def seznam(request):
    qs = _zpravy(request).annotate(pocet_priloh=Count("prilohy"))
    stav = request.GET.get("stav", "")
    if stav in PrijataZprava.Stav.values:
        qs = qs.filter(stav=stav)
    hledat = request.GET.get("q", "").strip()
    if hledat:
        qs = qs.filter(Q(predmet__icontains=hledat) | Q(odesilatel__icontains=hledat)
                       | Q(prilohy__nazev__icontains=hledat)).distinct()
    return render(request, "ingest/seznam.html", {
        "zpravy": qs[:300], "stav": stav, "q": hledat,
        "stavy": PrijataZprava.Stav.choices,
    })


@modul_vyzadovan("ingest")
def detail(request, pk):
    z = get_object_or_404(_zpravy(request), pk=pk)
    prilohy = list(z.prilohy.all())
    nahled = next((p for p in prilohy if p.typ == Priloha.Typ.PDF), None)
    return render(request, "ingest/detail.html", {"z": z, "prilohy": prilohy, "nahled": nahled})


@xframe_options_sameorigin
@modul_vyzadovan("ingest")
def priloha(request, pk):
    """Soubory nejsou na webu veřejně – posíláme je přes Django po kontrole oprávnění."""
    p = get_object_or_404(Priloha.objects.select_related("zprava"), pk=pk,
                          zprava__in=_zpravy(request))
    if not p.soubor:
        raise Http404
    inline = p.typ == Priloha.Typ.PDF and not request.GET.get("stahnout")
    ctype = "application/pdf" if p.typ == Priloha.Typ.PDF else (
        mimetypes.guess_type(p.nazev)[0] or "application/octet-stream")
    if not inline and ctype.startswith("text/"):
        ctype = "application/octet-stream"
    odp = FileResponse(p.soubor.open("rb"), as_attachment=not inline, filename=p.nazev, content_type=ctype)
    odp["X-Content-Type-Options"] = "nosniff"
    return odp


@modul_vyzadovan("ingest")
def eml(request, pk):
    z = get_object_or_404(_zpravy(request), pk=pk)
    if not z.eml:
        raise Http404
    return FileResponse(z.eml.open("rb"), as_attachment=True, filename=f"zprava-{z.pk}.eml",
                        content_type="message/rfc822")
