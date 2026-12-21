import logging
import mimetypes

from django.contrib import messages
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from core.pristup import modul_vyzadovan

from . import katalog, sluzby, upominky
from .forms import (DodavatelForm, DokumentForm, HromadneForm, IncidentForm, NastaveniForm, OpatreniForm,
                    OsobaForm, RegistraceForm, RizikoForm, SkoleniForm, UkolForm, VerzeForm)
from .models import (Dodavatel, Dokument, Incident, Nastaveni, Opatreni, Osoba, PrehledVerze, Registrace, Riziko,
                     Skoleni, Ukol)

log = logging.getLogger(__name__)
M = "kyber"
MAX_SOUBOR = 20 * 1024 * 1024


POVOLENE = {".pdf": b"%PDF-", ".docx": b"PK", ".xlsx": b"PK", ".odt": b"PK", ".ods": b"PK", ".zfo": b"0"}


def over_soubor(nazev, data):
    """Přípona i začátek obsahu – nevěříme jen příponě."""
    import os
    ext = os.path.splitext(nazev.lower())[1]
    if ext not in POVOLENE:
        raise ValueError("podporované jsou PDF, DOCX, XLSX, ODT, ODS a ZFO.")
    if not data.startswith(POVOLENE[ext]):
        raise ValueError(f"obsah neodpovídá příponě {ext}.")


def _d(d):
    return f"{d:%d.%m.%Y}" if d else "—"


def _termin(d, hotovo=False):
    if not d:
        return "—"
    zbyva = (d - timezone.localdate()).days
    if hotovo or zbyva > 14:
        return _d(d)
    cls = "cervene" if zbyva < 0 else "oranzove"
    return format_html('<span class="{}">{}</span>', cls, _d(d))


# ---------------------------------------------------------------- přehled

@modul_vyzadovan(M)
def prehled(request):
    f = request.firma
    reg = Registrace.objects.filter(firma=f).first()
    st = sluzby.statistika(f)
    ukoly = Ukol.objects.filter(firma=f, stav__in=[Ukol.Stav.OTEVRENY, Ukol.Stav.KONTROLA]).select_related("odpovedna")
    incidenty = Incident.objects.filter(firma=f).exclude(stav=Incident.Stav.UZAVRENO)
    rizika = Riziko.objects.filter(firma=f).exclude(stav__in=[Riziko.Stav.OSETRENO, Riziko.Stav.AKCEPTOVANO])
    dnes = timezone.localdate()
    posledni_verze = PrehledVerze.objects.filter(firma=f).first()
    upozorneni = []
    if not Osoba.objects.filter(firma=f, poverena=True, aktivni=True).exists():
        upozorneni.append("Není určena osoba pověřená kybernetickou bezpečností (§ 4 písm. a) – založte ji v Osobách.")
    if not Nastaveni.pro(f).unosna_ujma.strip():
        upozorneni.append("Není stanovena únosná míra újmy (§ 14 odst. 1 písm. a) – doplňte v Nastavení.")
    if reg and not reg.datum_doruceni:
        upozorneni.append("U registrace chybí datum doručení rozhodnutí – bez něj nejdou spočítat lhůty.")
    if posledni_verze and (dnes - posledni_verze.vytvoreno.date()).days > 365:
        upozorneni.append("Přehled opatření nebyl aktualizován déle než rok (§ 3 odst. 2 písm. b).")
    return render(request, "kyber/prehled.html", {
        "zalozka": "prehled", "reg": reg, "st": st, "ukoly": ukoly, "incidenty": incidenty,
        "rizika_n": rizika.count(), "zbyva": sluzby.zbyva_dni(reg.termin_opatreni) if reg else None,
        "upozorneni": upozorneni, "posledni_verze": posledni_verze, "dnes": dnes,
    })


# ---------------------------------------------------------------- registrace a dokumenty

@modul_vyzadovan(M)
def registrace(request):
    f = request.firma
    reg = Registrace.objects.filter(firma=f).first()
    return render(request, "kyber/registrace.html", {
        "zalozka": "registrace", "reg": reg,
        "dokumenty": Dokument.objects.filter(firma=f).select_related("nahral"),
        "druhy": Dokument.Druh.choices,
    })


@require_POST
@modul_vyzadovan(M, zapis=True)
def nahrat(request):
    f = request.firma
    soubory = request.FILES.getlist("soubory")
    if not soubory:
        messages.warning(request, "Vyberte soubor.")
        return redirect("kyber:registrace")
    druh = request.POST.get("druh", "")
    for s in soubory:
        if s.size > MAX_SOUBOR:
            messages.error(request, f"{s.name}: soubor je větší než 20 MB.")
            continue
        data = s.read()
        try:
            over_soubor(s.name, data)
        except Exception as e:
            messages.error(request, f"{s.name}: {e}")
            continue
        hlasky = []
        try:
            d = sluzby.nahraj_dokument(f, request.user, s.name, data, druh=druh, hlasky=hlasky)
        except sluzby.ChybaDokumentu as e:
            messages.warning(request, str(e))
            continue
        for uroven, text in hlasky:
            getattr(messages, uroven)(request, text)
        if not hlasky:
            messages.success(request, f"Uloženo: {d.nazev}")
    reg = Registrace.objects.filter(firma=f).first()
    if reg and reg.datum_doruceni:
        n = sluzby.ukoly_z_registrace(reg)
        if n:
            messages.info(request, f"Založeno {n} úkolů z registrace.")
    return redirect("kyber:registrace")


@modul_vyzadovan(M, zapis=True)
def registrace_upravit(request):
    f = request.firma
    reg = Registrace.objects.filter(firma=f).first() or Registrace(firma=f, nazev=f.nazev, ico=f.ico)
    form = RegistraceForm(request.POST or None, instance=reg, firma=f)
    if request.method == "POST" and form.is_valid():
        reg = form.save()
        n = sluzby.ukoly_z_registrace(reg)
        if not Opatreni.objects.filter(firma=f).exists():
            sluzby.zaloz_katalog(f, termin=reg.termin_opatreni)
            messages.info(request, "Založen přehled bezpečnostních opatření podle vyhlášky 410/2025.")
        messages.success(request, "Registrace uložena." + (f" Založeno {n} úkolů." if n else ""))
        return redirect("kyber:registrace")
    return _formular(request, form, "Registrace NÚKIB", reverse("kyber:registrace"), "registrace")


@xframe_options_sameorigin
@modul_vyzadovan(M)
def dokument(request, pk):
    d = get_object_or_404(Dokument, pk=pk, firma=request.firma)
    ctype = mimetypes.guess_type(d.soubor.name)[0] or "application/octet-stream"
    inline = ctype == "application/pdf" and "stahnout" not in request.GET
    return FileResponse(d.soubor.open("rb"), as_attachment=not inline,
                        filename=d.soubor.name.rsplit("/", 1)[-1], content_type=ctype)


@modul_vyzadovan(M, zapis=True)
def dokument_upravit(request, pk):
    d = get_object_or_404(Dokument, pk=pk, firma=request.firma)
    if request.method == "POST" and "smazat" in request.POST:
        d.soubor.delete(save=False)
        d.delete()
        messages.success(request, "Dokument smazán.")
        return redirect("kyber:registrace")
    form = DokumentForm(request.POST or None, instance=d, firma=request.firma)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("kyber:registrace")
    return _formular(request, form, d.nazev, reverse("kyber:registrace"), "registrace", smazat=True)


# ---------------------------------------------------------------- přehled opatření

@modul_vyzadovan(M)
def opatreni(request):
    f = request.firma
    qs = Opatreni.objects.filter(firma=f).select_related("odpovedna")
    stav = request.GET.get("stav", "")
    if stav == "problem":
        qs = [o for o in qs if o.problem]
    elif stav in Opatreni.Stav.values:
        qs = qs.filter(stav=stav)
    elif stav == "povinne":
        qs = qs.filter(povinne=True)
    skupiny = {}
    for o in qs:
        skupiny.setdefault(o.oblast, []).append(o)
    return render(request, "kyber/opatreni.html", {
        "zalozka": "opatreni", "skupiny": [(k, katalog.OBLASTI.get(k, ""), v) for k, v in skupiny.items()],
        "stav": stav, "stavy": Opatreni.Stav.choices, "st": sluzby.statistika(f),
        "hromadne": HromadneForm(firma=f), "prazdny": not Opatreni.objects.filter(firma=f).exists(),
        "znění": katalog.ZNENI_URL,
    })


@modul_vyzadovan(M, zapis=True)
def opatreni_upravit(request, pk):
    o = get_object_or_404(Opatreni, pk=pk, firma=request.firma)
    form = OpatreniForm(request.POST or None, instance=o, firma=request.firma)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"{o.kod} uloženo.")
        dalsi = Opatreni.objects.filter(firma=request.firma, poradi__gt=o.poradi).order_by("poradi").first()
        if "dalsi" in request.POST and dalsi:
            return redirect("kyber:opatreni_upravit", dalsi.pk)
        return redirect(f"{reverse('kyber:opatreni')}#o{o.pk}")
    return render(request, "kyber/opatreni_form.html", {
        "zalozka": "opatreni", "o": o, "form": form, "rizika": o.rizika.all()})


@require_POST
@modul_vyzadovan(M, zapis=True)
def opatreni_zalozit(request):
    reg = Registrace.objects.filter(firma=request.firma).first()
    n = sluzby.zaloz_katalog(request.firma, termin=reg.termin_opatreni if reg else None)
    messages.success(request, f"Doplněno {n} opatření z vyhlášky 410/2025." if n else "Přehled je kompletní.")
    return redirect("kyber:opatreni")


@require_POST
@modul_vyzadovan(M, zapis=True)
def opatreni_hromadne(request):
    form = HromadneForm(request.POST, firma=request.firma)
    ids = request.POST.getlist("vyber")
    if form.is_valid() and ids:
        zmena = {k: v for k, v in form.cleaned_data.items() if v}
        if zmena:
            n = Opatreni.objects.filter(firma=request.firma, pk__in=ids).update(**zmena)
            messages.success(request, f"Upraveno {n} opatření.")
    else:
        messages.warning(request, "Zaškrtněte opatření a vyplňte osobu nebo termín.")
    return redirect(request.POST.get("zpet") or "kyber:opatreni")


@modul_vyzadovan(M)
def tisk(request, pk=None):
    """Tisková podoba přehledu (příloha č. 1) – aktuální nebo uzavřená verze."""
    f = request.firma
    verze = get_object_or_404(PrehledVerze, pk=pk, firma=f) if pk else None
    if verze:
        radky = verze.data
    else:
        radky = [{"kod": o.kod, "oblast": o.oblast, "text": o.text, "povinne": o.povinne, "stav": o.stav,
                  "stav_text": o.get_stav_display(), "popis": o.popis, "priorita": o.priorita,
                  "termin": o.termin, "odpovedna": o.odpovedna.jmeno if o.odpovedna_id else ""}
                 for o in Opatreni.objects.filter(firma=f).select_related("odpovedna")]
    from datetime import date
    for r in radky:
        t = r.get("termin")
        if isinstance(t, str):
            t = date.fromisoformat(t)
        r["termin"] = _d(t) if t else ""
    return render(request, "kyber/tisk.html", {
        "radky": radky, "verze": verze, "reg": Registrace.objects.filter(firma=f).first(),
        "oblasti": katalog.OBLASTI, "dnes": timezone.localdate(), "katalog_verze": katalog.VERZE_KATALOGU,
    })


@modul_vyzadovan(M)
def verze(request):
    f = request.firma
    form = VerzeForm(request.POST or None)
    if request.method == "POST":
        from core.pristup import muze_zapisovat
        if not muze_zapisovat(request):
            messages.error(request, "Nemáte oprávnění.")
        elif form.is_valid():
            v = sluzby.uzavri_verzi(f, request.user, **form.cleaned_data)
            messages.success(request, f"Uzavřena verze přehledu ze dne {v.vytvoreno:%d.%m.%Y}.")
            return redirect("kyber:verze")
    return render(request, "kyber/verze.html", {
        "zalozka": "opatreni", "verze": PrehledVerze.objects.filter(firma=f).select_related("vytvoril"),
        "form": form})


# ---------------------------------------------------------------- obecné seznamy a formuláře

def _formular(request, form, nadpis, zpet, zalozka, smazat=False, poznamka=""):
    return render(request, "kyber/formular.html", {"form": form, "nadpis": nadpis, "zpet": zpet,
                                                   "zalozka": zalozka, "smazat": smazat, "poznamka": poznamka})


def _crud(request, pk, model, form_cls, nazev, seznam_url, zalozka, initial=None, po_ulozeni=None, poznamka=""):
    obj = get_object_or_404(model, pk=pk, firma=request.firma) if pk else model(firma=request.firma)
    if request.method == "POST" and pk and "smazat" in request.POST:
        obj.delete()
        messages.success(request, f"Smazáno: {obj}")
        return redirect(seznam_url)
    form = form_cls(request.POST or None, instance=obj, firma=request.firma, initial=initial)
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        if po_ulozeni:
            r = po_ulozeni(obj)
            if r:
                return r
        messages.success(request, f"Uloženo: {obj}")
        return redirect(seznam_url)
    return _formular(request, form, f"{nazev}: {obj}" if pk else f"Nový záznam – {nazev}",
                     reverse(seznam_url), zalozka, smazat=bool(pk), poznamka=poznamka)


def _seznam(request, zalozka, nadpis, hlavicka, radky, nova_url=None, popis="", akce=None, filtry=None):
    return render(request, "kyber/seznam.html", {
        "zalozka": zalozka, "nadpis": nadpis, "hlavicka": hlavicka, "radky": radky,
        "nova_url": nova_url, "popis": popis, "akce": akce or [], "filtry": filtry or []})


# osoby
@modul_vyzadovan(M)
def osoby(request):
    radky = [(reverse("kyber:osoba", args=[o.pk]), [
        format_html("<strong>{}</strong>", o.jmeno), o.role or "—", o.email or "—",
        ", ".join(n for n, a in [("pověřená osoba", o.poverena), ("vedení", o.vedeni),
                                 ("administrátor", o.administrator)] if a) or "—",
        "ano" if o.aktivni else "ne"]) for o in Osoba.objects.filter(firma=request.firma)]
    return _seznam(request, "osoby", "Osoby", ["Jméno", "Role", "E-mail", "Funkce v KB", "Aktivní"], radky,
                   reverse("kyber:osoba_nova"),
                   "Odpovědné osoby za opatření, rizika a úkoly. Nemusí mít účet v aplikaci – upomínky chodí na e-mail.")


@modul_vyzadovan(M, zapis=True)
def osoba(request, pk=None):
    return _crud(request, pk, Osoba, OsobaForm, "osoba", "kyber:osoby", "osoby")


# úkoly
@modul_vyzadovan(M)
def ukoly(request):
    vse = request.GET.get("vse")
    qs = Ukol.objects.filter(firma=request.firma).select_related("odpovedna")
    if not vse:
        qs = qs.filter(stav__in=[Ukol.Stav.OTEVRENY, Ukol.Stav.KONTROLA])
    radky = [(reverse("kyber:ukol", args=[u.pk]), [
        _termin(u.termin, not u.otevreny), format_html("<strong>{}</strong>", u.nazev), u.zdroj or "—",
        u.odpovedna.jmeno if u.odpovedna_id else "—",
        format_html('<span class="stav stav-k-{}">{}</span>', u.stav, u.get_stav_display())]) for u in qs]
    return _seznam(request, "ukoly", "Úkoly", ["Termín", "Úkol", "Zdroj", "Odpovídá", "Stav"], radky,
                   reverse("kyber:ukol_novy"),
                   filtry=[("Otevřené", "?", not vse), ("Všechny", "?vse=1", bool(vse))])


@modul_vyzadovan(M, zapis=True)
def ukol(request, pk=None):
    def po(u):
        if u.stav == Ukol.Stav.SPLNENO and not u.splneno:
            u.stav = Ukol.Stav.OTEVRENY
            sluzby.splnit_ukol(u)
            if u.opakovat_mesicu:
                messages.info(request, "Úkol splněn, založen další termín.")
    return _crud(request, pk, Ukol, UkolForm, "úkol", "kyber:ukoly", "ukoly", po_ulozeni=po)


# rizika
@modul_vyzadovan(M)
def rizika(request):
    qs = Riziko.objects.filter(firma=request.firma).select_related("vlastnik")
    radky = [(reverse("kyber:riziko", args=[r.pk]), [
        format_html('<span class="riziko riziko-{}">{}</span>', r.uroven_text.replace("é", "e"), r.uroven),
        format_html("<strong>{}</strong><br><small>{}</small>", r.nazev, r.aktivum),
        f"{r.dopad} × {r.pravdepodobnost}", r.get_stav_display(),
        r.vlastnik.jmeno if r.vlastnik_id else "—", _termin(r.termin, r.stav == Riziko.Stav.OSETRENO)])
        for r in sorted(qs, key=lambda r: (r.stav in ("osetreno", "akceptovano"), -r.uroven))]
    akce = [("Založit vzorová rizika ISP", reverse("kyber:rizika_vzorova"))] \
        if not Riziko.objects.filter(firma=request.firma).exists() else []
    return _seznam(request, "rizika", "Registr rizik",
                   ["Úroveň", "Riziko / aktivum", "Dopad × pravd.", "Stav", "Vlastník", "Termín"], radky,
                   reverse("kyber:riziko_nove"),
                   "Formální analýza rizik se v nižším režimu nevyžaduje – registr slouží k doložení přiměřenosti "
                   "opatření (§ 3 odst. 1 písm. a) a k evidenci návrhů. Úroveň = dopad × pravděpodobnost (1–16).",
                   akce=akce)


@modul_vyzadovan(M, zapis=True)
def riziko(request, pk=None):
    return _crud(request, pk, Riziko, RizikoForm, "riziko", "kyber:rizika", "rizika")


@require_POST
@modul_vyzadovan(M, zapis=True)
def rizika_vzorova(request):
    if not Opatreni.objects.filter(firma=request.firma).exists():
        sluzby.zaloz_katalog(request.firma)
    n = sluzby.vzorova_rizika(request.firma)
    messages.success(request, f"Založeno {n} vzorových rizik – projděte je a upravte dopad a pravděpodobnost.")
    return redirect("kyber:rizika")


# incidenty
@modul_vyzadovan(M)
def incidenty(request):
    radky = []
    for i in Incident.objects.filter(firma=request.firma).select_related("resitel"):
        lh = i.nejblizsi_lhuta
        radky.append((reverse("kyber:incident", args=[i.pk]), [
            f"{timezone.localtime(i.zjisteno):%d.%m.%Y %H:%M}", format_html("<strong>{}</strong>", i.nazev),
            i.get_stav_display(),
            mark_safe('<span class="stav stav-d-chyba">významný</span>') if i.vyznamny else "ne",
            format_html('<span class="cervene">{} do {}</span>', lh[0], f"{timezone.localtime(lh[1]):%d.%m. %H:%M}")
            if lh else "—"]))
    return _seznam(request, "incidenty", "Události a incidenty",
                   ["Zjištěno", "Název", "Stav", "Významnost", "Nejbližší lhůta"], radky,
                   reverse("kyber:incident_novy"),
                   "Hlásí se jen incidenty s významným dopadem (§ 15 ZKB, § 14 vyhl.) přes Portál NÚKIB: prvotní "
                   "hlášení do 24 h od vyhodnocení, oznámení do 72 h, závěrečná zpráva do 30 dnů od vyřešení.")


@modul_vyzadovan(M)
def incident(request, pk=None):
    from core.pristup import muze_zapisovat
    i = get_object_or_404(Incident, pk=pk, firma=request.firma) if pk else None
    puvodne_vyznamny = bool(i and i.vyznamny and i.vyhodnoceno)
    if request.method == "POST" and not muze_zapisovat(request):
        messages.error(request, "Nemáte oprávnění.")
        return redirect("kyber:incidenty")
    if request.method == "POST" and i and "smazat" in request.POST:
        i.delete()
        return redirect("kyber:incidenty")
    form = IncidentForm(request.POST or None, instance=i or Incident(firma=request.firma), firma=request.firma)
    if request.method == "POST" and form.is_valid():
        i = form.save(commit=False)
        if not i.zalozil_id:
            i.zalozil = request.user
        if i.stav != Incident.Stav.UDALOST and not i.vyhodnoceno:
            i.vyhodnoceno = timezone.now()
        i.save()
        if i.vyznamny and i.vyhodnoceno and not puvodne_vyznamny:
            upominky.upozornit_na_incident(i, request.build_absolute_uri(reverse("kyber:incident", args=[i.pk])))
            messages.warning(request, "Incident je VÝZNAMNÝ – prvotní hlášení do 24 hodin. Odesláno upozornění.")
        else:
            messages.success(request, "Uloženo.")
        return redirect("kyber:incident", i.pk)
    return render(request, "kyber/incident.html", {
        "zalozka": "incidenty", "i": i, "form": form, "ujma": Nastaveni.pro(request.firma).unosna_ujma,
        "now": timezone.now()})


# školení
@modul_vyzadovan(M)
def skoleni(request):
    radky = [(reverse("kyber:skoleni_upravit", args=[s.pk]), [
        _d(s.datum), s.get_typ_display(), format_html("<strong>{}</strong>", s.tema),
        ", ".join(o.jmeno for o in s.ucastnici.all()) or "—", _termin(s.pristi)])
        for s in Skoleni.objects.filter(firma=request.firma).prefetch_related("ucastnici")]
    return _seznam(request, "skoleni", "Školení", ["Datum", "Typ", "Téma", "Účastníci", "Příští"], radky,
                   reverse("kyber:skoleni_nove"),
                   "§ 5 odst. 2–3: vstupní a pravidelná školení uživatelů, školení vedení, odborná školení "
                   "administrátorů a pověřené osoby. Doporučená témata (příloha č. 3): "
                   + "; ".join(katalog.PRILOHA_3) + ".")


@modul_vyzadovan(M, zapis=True)
def skoleni_upravit(request, pk=None):
    return _crud(request, pk, Skoleni, SkoleniForm, "školení", "kyber:skoleni", "skoleni",
                 initial={"datum": timezone.localdate()} if not pk else None)


# dodavatelé
@modul_vyzadovan(M)
def dodavatele(request):
    radky = [(reverse("kyber:dodavatel", args=[d.pk]), [
        format_html("<strong>{}</strong>", d.nazev), d.predmet or "—", "ano" if d.vyznamny else "—",
        "ano" if d.vzdaleny_pristup else "—",
        format_html('<span class="{}">{}</span>', "" if d.smlouva_ok else "cervene", "ano" if d.smlouva_ok else "ne"),
        _termin(d.revize)]) for d in Dodavatel.objects.filter(firma=request.firma)]
    return _seznam(request, "dodavatele", "Dodavatelé",
                   ["Dodavatel", "Předmět", "Významný", "Vzdálený přístup", "Smlouva dle př. 2", "Revize"], radky,
                   reverse("kyber:dodavatel_novy"),
                   "§ 3 odst. 5: smlouvy s dodavateli mají obsahovat náležitosti přílohy č. 2 – mj. "
                   + "; ".join(katalog.PRILOHA_2) + ". Úplný výčet ověřte ve Sbírce.")


@modul_vyzadovan(M, zapis=True)
def dodavatel(request, pk=None):
    return _crud(request, pk, Dodavatel, DodavatelForm, "dodavatel", "kyber:dodavatele", "dodavatele")


# nastavení
@modul_vyzadovan(M, zapis=True)
def nastaveni(request):
    n = Nastaveni.pro(request.firma)
    form = NastaveniForm(request.POST or None, instance=n, firma=request.firma)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Nastavení uloženo.")
        return redirect("kyber:prehled")
    return _formular(request, form, "Nastavení", reverse("kyber:prehled"), "nastaveni",
                     poznamka="Upomínky chodí odpovědným osobám (bez osoby → pověřené osobě) 30, 14, 7, 3, 1 a 0 dní "
                              "před termínem, po termínu jednou týdně. Kopie dostávají vše a v pondělí souhrn.")
