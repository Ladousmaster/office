"""-K1 Přijaté faktury – prohlížení přijatých e-mailů a příloh v aplikaci (ne v adminu)."""
import mimetypes
import os

from django.conf import settings
from django.contrib import messages
from django.db.models import Count, Q
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin

from core.pristup import modul_vyzadovan

from . import doklady as sluzby
from .forms import DokladForm, RucneZapsanoForm
from .models import Priloha, PrijataZprava, PrijatyDoklad


def _zpravy(request):
    """Zprávy aktivní firmy; superuser navíc vidí nezařazené (bez firmy)."""
    q = Q(firma=request.firma)
    if request.user.is_superuser:
        q |= Q(firma__isnull=True)
    return PrijataZprava.objects.filter(q)


@modul_vyzadovan("ingest")
def zpravy(request):
    qs = _zpravy(request).annotate(pocet_priloh=Count("prilohy"))
    stav = request.GET.get("stav", "")
    if stav in PrijataZprava.Stav.values:
        qs = qs.filter(stav=stav)
    hledat = request.GET.get("q", "").strip()
    if hledat:
        qs = qs.filter(Q(predmet__icontains=hledat) | Q(odesilatel__icontains=hledat)
                       | Q(prilohy__nazev__icontains=hledat)).distinct()
    return render(request, "ingest/zpravy.html", {
        "zpravy": qs[:300], "stav": stav, "q": hledat,
        "stavy": PrijataZprava.Stav.choices,
    })


@modul_vyzadovan("ingest")
def detail(request, pk):
    z = get_object_or_404(_zpravy(request), pk=pk)
    prilohy = list(z.prilohy.all())
    nahled = next((p for p in prilohy if p.typ == Priloha.Typ.PDF), None)
    return render(request, "ingest/detail.html", {"z": z, "prilohy": prilohy, "nahled": nahled,
                                                  "doklady": z.doklady.all()})


# --- přijaté doklady --------------------------------------------------------------------
STAVY_SEZNAMU = [("", "Vše"), ("kontrola", "Ke kontrole"), ("schvaleno", "Čeká na zápis"),
                 ("zapsano", "Zapsáno"), ("chyba", "Chyba zápisu"), ("zamitnuto", "Zamítnuto")]


@modul_vyzadovan("ingest")
def seznam(request):
    qs = PrijatyDoklad.objects.filter(firma=request.firma).select_related("typ_dokladu", "zprava")
    stav = request.GET.get("stav", "kontrola" if "stav" not in request.GET else "")
    if stav in PrijatyDoklad.Stav.values:
        qs = qs.filter(stav=stav)
    hledat = request.GET.get("q", "").strip()
    if hledat:
        qs = qs.filter(Q(dodavatel_nazev__icontains=hledat) | Q(dodavatel_ico=hledat)
                       | Q(cislo_dokladu__icontains=hledat) | Q(variabilni_symbol=hledat)
                       | Q(flexi_kod__icontains=hledat) | Q(reference__icontains=hledat))
    pocty = dict(PrijatyDoklad.objects.filter(firma=request.firma).values_list("stav")
                 .annotate(n=Count("id")).values_list("stav", "n"))
    bez_dokladu = _zpravy(request).filter(stav=PrijataZprava.Stav.PRIJATO).count()
    return render(request, "ingest/doklady.html", {
        "doklady": qs[:300], "stav": stav, "q": hledat, "stavy": STAVY_SEZNAMU, "pocty": pocty,
        "cekajici_zpravy": bez_dokladu,
    })


def _dalsi_ke_kontrole(d):
    return (PrijatyDoklad.objects.filter(firma=d.firma, stav=PrijatyDoklad.Stav.KE_KONTROLE)
            .exclude(pk=d.pk).order_by("vytvoreno").first())


@modul_vyzadovan("ingest")
def doklad(request, pk):
    d = get_object_or_404(PrijatyDoklad.objects.select_related("zprava", "priloha", "typ_dokladu"),
                          pk=pk, firma=request.firma)
    form = DokladForm(instance=d, firma=request.firma) if d.upravitelny else None
    rucne_form = RucneZapsanoForm()

    if request.method == "POST":
        from core.pristup import muze_zapisovat
        if not muze_zapisovat(request):
            raise PermissionDenied
        akce = request.POST.get("akce", "")

        if akce in ("ulozit", "schvalit") and d.upravitelny:
            form = DokladForm(request.POST, instance=d, firma=request.firma)
            if form.is_valid():
                d = form.save()
                kontroly = sluzby.prepocitej_kontroly(d)
                if akce == "ulozit":
                    messages.success(request, "Uloženo.")
                    return redirect("ingest:doklad", d.pk)
                if any(k["uroven"] == "chyba" for k in kontroly):
                    messages.error(request, "Doklad má chyby – opravte je, než ho schválíte.")
                    return redirect("ingest:doklad", d.pk)
                return _schvalit(request, d)

        elif akce == "zapsat" and d.stav in (d.Stav.SCHVALENO, d.Stav.CHYBA):
            return _schvalit(request, d)

        elif akce == "zamitnout" and d.stav in (d.Stav.KE_KONTROLE, d.Stav.SCHVALENO, d.Stav.CHYBA):
            d.stav = d.Stav.ZAMITNUTO
            d.save(update_fields=["stav", "zmeneno"])
            messages.info(request, "Doklad zamítnut (nebude se zapisovat do ABRY).")
            return _pokracovat(d)

        elif akce == "obnovit" and d.stav == d.Stav.ZAMITNUTO:
            d.stav = d.Stav.KE_KONTROLE
            d.save(update_fields=["stav", "zmeneno"])
            sluzby.prepocitej_kontroly(d)
            return redirect("ingest:doklad", d.pk)

        elif akce == "rucne" and d.stav in (d.Stav.SCHVALENO, d.Stav.CHYBA, d.Stav.KE_KONTROLE):
            rucne_form = RucneZapsanoForm(request.POST)
            if rucne_form.is_valid():
                d.flexi_kod = rucne_form.cleaned_data["flexi_kod"]
                d.stav, d.zapsano, d.zapsal, d.chyba = d.Stav.ZAPSANO, timezone.now(), request.user, ""
                d.save()
                messages.success(request, f"Označeno jako zapsané ručně ({d.flexi_kod}).")
                return _pokracovat(d)

        elif akce == "vytezit" and d.stav == d.Stav.KE_KONTROLE:
            zprava = d.zprava
            try:
                nove = sluzby.vytez_zpravu(zprava, znovu=True, llm=False)
            except ValueError as e:
                messages.error(request, str(e))
                return redirect("ingest:doklad", d.pk)
            if not nove:
                messages.info(request, "Faktura se vytěží pomocí AI na pozadí – do pár minut bude v seznamu.")
                return redirect("ingest:seznam")
            messages.info(request, "Vytěženo znovu.")
            return redirect("ingest:doklad", nove[0].pk)

    return render(request, "ingest/doklad.html", {
        "d": d, "form": form, "rucne_form": rucne_form,
        "chyb": d.pocet_chyb, "dalsi": _dalsi_ke_kontrole(d),
        "flexi": _flexi_pripraveno(d),
    })


@modul_vyzadovan("ingest", zapis=True)
def nahrat(request):
    """Ruční nahrání faktur ze souborů (PDF, ISDOC). Každé PDF = jeden doklad."""
    from .nahrani import NahraniChyba, over_soubor, seskup, uloz
    if request.method == "POST":
        soubory = request.FILES.getlist("soubory")
        if not soubory:
            messages.error(request, "Vyberte aspoň jeden soubor.")
            return redirect("ingest:nahrat")
        if len(soubory) > 20:
            messages.error(request, "Najednou nejvýš 20 souborů.")
            return redirect("ingest:nahrat")
        nactene = []
        try:
            for f in soubory:
                if f.size > settings.INGEST_MAX_PRILOHA:
                    raise NahraniChyba(f"{f.name}: soubor je příliš velký.")
                data = f.read()
                over_soubor(f.name, data)
                nactene.append((os.path.basename(f.name), data))
        except NahraniChyba as e:
            messages.error(request, str(e))
            return redirect("ingest:nahrat")

        doklady, na_pozadi, duplicity = [], 0, 0
        for skupina in seskup(nactene):
            z = uloz(request.firma, request.user, skupina)
            duplicity += z.prilohy.filter(duplicita=True).count()
            nove = sluzby.vytez_zpravu(z, llm=False)
            if nove:
                doklady.extend(nove)
            else:
                na_pozadi += 1
        if duplicity:
            messages.warning(request, f"{duplicity} soubor(ů) už dříve přišlo – zkontrolujte duplicity.")
        if na_pozadi:
            messages.info(request, f"{na_pozadi} faktur(a) se vytěží pomocí AI na pozadí – do pár minut budou v seznamu.")
        if len(doklady) == 1:
            messages.success(request, "Nahráno a vytěženo.")
            return redirect("ingest:doklad", doklady[0].pk)
        if doklady:
            messages.success(request, f"Nahráno a vytěženo: {len(doklady)} dokladů.")
        return redirect("ingest:seznam")
    return render(request, "ingest/nahrat.html", {"limit_mb": settings.INGEST_MAX_PRILOHA // 1024 // 1024})


def _flexi_pripraveno(d):
    from django.conf import settings
    return bool(settings.FLEXI_USER and settings.FLEXI_PASSWORD and d.firma.flexi_kod)


def _pokracovat(d):
    dalsi = _dalsi_ke_kontrole(d)
    return redirect("ingest:doklad", dalsi.pk) if dalsi else redirect("ingest:seznam")


def _schvalit(request, d):
    """Schválení: když je Flexi dostupné, rovnou zapsat; jinak čeká ve stavu Schváleno."""
    if d.stav == d.Stav.KE_KONTROLE:
        d.stav = d.Stav.SCHVALENO
        d.save(update_fields=["stav", "zmeneno"])
    if not _flexi_pripraveno(d):
        messages.info(request, "Schváleno. Do ABRY se zapíše, až bude nastavené spojení s Flexi.")
        return _pokracovat(d)
    from flexi.zapis import ZapisChyba, zapis_prijatou
    try:
        zapis_prijatou(d, request.user)
        messages.success(request, f"Zapsáno do ABRY jako {d.flexi_kod}.")
        return _pokracovat(d)
    except ZapisChyba as e:
        messages.error(request, f"Zápis do ABRY se nepovedl: {e}")
        return redirect("ingest:doklad", d.pk)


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
