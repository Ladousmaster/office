from django import forms

from .models import (Dodavatel, Dokument, Incident, Nastaveni, Opatreni, Osoba, Registrace, Riziko, Skoleni,
                     Ukol)

DATUM = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
CAS = forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")
TXT = forms.Textarea(attrs={"rows": 3})


class FiremniForm(forms.ModelForm):
    """Omezí výběr osob/opatření na aktuální firmu. `sirky` = šířka pole v mřížce (s4/s6/s12)."""
    sirky = {}

    def __init__(self, *a, firma, **kw):
        super().__init__(*a, **kw)
        self.firma = firma
        for f in self.fields.values():
            qs = getattr(f, "queryset", None)
            if qs is not None and hasattr(qs.model, "firma"):
                f.queryset = qs.filter(firma=firma)
                if qs.model is Osoba:
                    f.queryset = f.queryset.filter(aktivni=True)
        for k, f in self.fields.items():
            if isinstance(f, forms.DateTimeField):
                f.input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M"]


class OpatreniForm(FiremniForm):
    sirky = {"stav": "s4", "priorita": "s4", "termin": "s4", "odpovedna": "s6", "overeno": "s6", "popis": "s12"}

    class Meta:
        model = Opatreni
        fields = ["stav", "priorita", "termin", "odpovedna", "overeno", "popis"]
        widgets = {"termin": DATUM, "overeno": DATUM, "popis": forms.Textarea(attrs={"rows": 5})}

    def clean(self):
        c = super().clean()
        stav, popis = c.get("stav"), (c.get("popis") or "").strip()
        if stav == Opatreni.Stav.NEZAVEDENO and self.instance.povinne:
            self.add_error("stav", "Toto opatření patří do povinného minima (§ 3 odst. 1 písm. b) – nelze nezavést.")
        if stav == Opatreni.Stav.NEZAVEDENO and not popis:
            self.add_error("popis", "U nezavedeného opatření je odůvodnění povinné.")
        if stav == Opatreni.Stav.PLAN and not c.get("termin"):
            self.add_error("termin", "Plánované opatření musí mít termín.")
        if stav == Opatreni.Stav.PLAN and not c.get("odpovedna"):
            self.add_error("odpovedna", "Plánované opatření musí mít odpovědnou osobu.")
        return c


class HromadneForm(forms.Form):
    odpovedna = forms.ModelChoiceField(Osoba.objects.none(), required=False, label="odpovědná osoba")
    termin = forms.DateField(required=False, widget=DATUM, label="termín")

    def __init__(self, *a, firma, **kw):
        super().__init__(*a, **kw)
        self.fields["odpovedna"].queryset = Osoba.objects.filter(firma=firma, aktivni=True)


class RegistraceForm(FiremniForm):
    sirky = {"nazev": "s8", "ico": "s4", "sidlo": "s8", "rezim": "s4", "spisova_znacka": "s4",
             "cj_rozhodnuti": "s4", "datum_rozhodnuti": "s4", "cj_ohlaseni": "s4", "datum_ohlaseni": "s4",
             "datum_doruceni": "s4", "sluzby": "s12", "poznamka": "s12"}

    class Meta:
        model = Registrace
        fields = ["nazev", "ico", "sidlo", "rezim", "spisova_znacka", "cj_rozhodnuti", "datum_rozhodnuti",
                  "cj_ohlaseni", "datum_ohlaseni", "datum_doruceni", "sluzby", "poznamka"]
        widgets = {"datum_rozhodnuti": DATUM, "datum_ohlaseni": DATUM, "datum_doruceni": DATUM, "sluzby": TXT,
                   "poznamka": TXT}


class DokumentForm(FiremniForm):
    sirky = {"druh": "s4", "nazev": "s8", "datum": "s6", "revize": "s6"}

    class Meta:
        model = Dokument
        fields = ["druh", "nazev", "datum", "revize"]
        widgets = {"datum": DATUM, "revize": DATUM}


class OsobaForm(FiremniForm):
    sirky = {"jmeno": "s6", "email": "s6", "role": "s6", "uzivatel": "s6"}

    class Meta:
        model = Osoba
        fields = ["jmeno", "email", "role", "uzivatel", "poverena", "vedeni", "administrator", "aktivni"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from core.models import User
        self.fields["uzivatel"].queryset = User.objects.filter(clenstvi__firma=self.firma).distinct()


class UkolForm(FiremniForm):
    sirky = {"nazev": "s8", "stav": "s4", "termin": "s4", "odpovedna": "s4", "opakovat_mesicu": "s4",
             "zdroj": "s4", "popis": "s12"}

    class Meta:
        model = Ukol
        fields = ["nazev", "stav", "termin", "odpovedna", "opakovat_mesicu", "zdroj", "popis"]
        widgets = {"termin": DATUM, "popis": TXT}


class RizikoForm(FiremniForm):
    sirky = {"nazev": "s12", "aktivum": "s4", "hrozba": "s4", "zranitelnost": "s4", "dopad": "s3",
             "pravdepodobnost": "s3", "stav": "s3", "termin": "s3", "vlastnik": "s6", "navrh": "s12",
             "opatreni": "s12", "zduvodneni": "s12"}

    class Meta:
        model = Riziko
        fields = ["nazev", "aktivum", "hrozba", "zranitelnost", "dopad", "pravdepodobnost", "stav", "termin",
                  "vlastnik", "navrh", "opatreni", "zduvodneni"]
        widgets = {"termin": DATUM, "navrh": TXT, "zduvodneni": forms.Textarea(attrs={"rows": 2}),
                   "opatreni": forms.SelectMultiple(attrs={"size": 8})}

    def clean(self):
        c = super().clean()
        if c.get("stav") == Riziko.Stav.AKCEPTOVANO and not (c.get("zduvodneni") or "").strip():
            self.add_error("zduvodneni", "Akceptované riziko potřebuje zdůvodnění.")
        return c


class IncidentForm(FiremniForm):
    sirky = {"nazev": "s8", "stav": "s4", "zjisteno": "s4", "vyhodnoceno": "s4", "vyreseno": "s4",
             "resitel": "s6", "cislo_nukib": "s6", "popis": "s12",
             "o_provoz": "s4", "o_uzivatele": "s4", "o_zdroje": "s4", "o_aktiva": "s4", "o_data": "s4",
             "o_pricina": "s4", "zaver": "s6", "prvotni_hlaseni": "s4", "oznameni": "s4",
             "zaverecna_zprava": "s4", "pricina": "s12"}

    class Meta:
        model = Incident
        fields = ["nazev", "stav", "zjisteno", "vyhodnoceno", "vyreseno", "resitel", "cislo_nukib", "popis",
                  "ujma_prekrocena", "umysl_vyloucen",
                  "o_provoz", "o_uzivatele", "o_zdroje", "o_aktiva", "o_data", "o_pricina", "zaver",
                  "prvotni_hlaseni", "oznameni", "zaverecna_zprava", "pricina"]
        widgets = {"zjisteno": CAS, "vyhodnoceno": CAS, "vyreseno": CAS, "prvotni_hlaseni": CAS,
                   "oznameni": CAS, "zaverecna_zprava": CAS, "popis": TXT, "pricina": TXT}


class SkoleniForm(FiremniForm):
    sirky = {"datum": "s4", "typ": "s4", "pristi": "s4", "tema": "s8", "lektor": "s4", "ucastnici": "s12",
             "poznamka": "s12"}

    class Meta:
        model = Skoleni
        fields = ["datum", "typ", "pristi", "tema", "lektor", "ucastnici", "poznamka"]
        widgets = {"datum": DATUM, "pristi": DATUM, "poznamka": TXT,
                   "ucastnici": forms.CheckboxSelectMultiple}


class DodavatelForm(FiremniForm):
    sirky = {"nazev": "s8", "ico": "s4", "predmet": "s8", "revize": "s4", "kontakt": "s12", "smlouva": "s12",
             "poznamka": "s12"}

    class Meta:
        model = Dodavatel
        fields = ["nazev", "ico", "predmet", "revize", "vyznamny", "vzdaleny_pristup", "smlouva_ok", "kontakt",
                  "smlouva", "poznamka"]
        widgets = {"revize": DATUM, "smlouva": TXT, "poznamka": TXT}


class NastaveniForm(FiremniForm):
    sirky = {"kopie": "s12", "unosna_ujma": "s12"}

    class Meta:
        model = Nastaveni
        fields = ["upominky", "kopie", "unosna_ujma"]
        widgets = {"unosna_ujma": forms.Textarea(attrs={"rows": 6})}


class VerzeForm(forms.Form):
    ucinnost = forms.CharField(label="vyhodnocení účinnosti opatření", widget=TXT, required=False)
    seznameno_vedeni = forms.DateField(label="vedení seznámeno dne", widget=DATUM, required=False)
