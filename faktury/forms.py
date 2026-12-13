import re

from django import forms
from django.db import models
from django.core.exceptions import ValidationError
from django.forms import inlineformset_factory

from .cesko import ico_normalizuj, ico_platne, iban_platny, ucet_platny
from .models import SablonaFaktury, CiselnaRada, FakturacniUdaje, Faktura, Odberatel, Polozka

DATUM = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class FakturaForm(forms.ModelForm):
    class Meta:
        model = Faktura
        fields = ["odberatel", "rada", "cislo", "evid_zakazka", "datum_vystaveni", "duzp", "datum_splatnosti", "forma_uhrady",
                  "variabilni_symbol", "konstantni_symbol", "zakazka", "prenesena_dph", "uvodni_text", "poznamka"]
        widgets = {"datum_vystaveni": DATUM, "duzp": DATUM, "datum_splatnosti": DATUM,
                   "uvodni_text": forms.Textarea(attrs={"rows": 2}), "poznamka": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, firma, platce=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["odberatel"].queryset = Odberatel.objects.filter(firma=firma, aktivni=True)
        self.fields["rada"].queryset = CiselnaRada.objects.filter(firma=firma)
        self.fields["cislo"].label = "Číslo faktury"
        self.fields["cislo"].help_text = "Prázdné = přidělí se z číselné řady při vystavení."
        self.firma = firma
        if firma.ma_modul("zakazky"):
            from zakazky.models import Zakazka
            otevrene = Zakazka.objects.filter(firma=firma).filter(
                models.Q(stav__in=Zakazka.OTEVRENE) | models.Q(pk=self.instance.evid_zakazka_id or 0))
            self.fields["evid_zakazka"].queryset = otevrene
            self.fields["evid_zakazka"].label = "Zakázka (evidence)"
            self.fields["evid_zakazka"].empty_label = "— bez zakázky —"
        else:
            del self.fields["evid_zakazka"]
        if not platce:
            del self.fields["prenesena_dph"]
            del self.fields["duzp"]

    def clean(self):
        d = super().clean()
        if d.get("datum_splatnosti") and d.get("datum_vystaveni") and d["datum_splatnosti"] < d["datum_vystaveni"]:
            self.add_error("datum_splatnosti", "Splatnost nemůže být dřív než vystavení.")
        vs = d.get("variabilni_symbol")
        if vs and not vs.isdigit():
            self.add_error("variabilni_symbol", "Variabilní symbol smí obsahovat jen číslice.")
        return d

    def clean_cislo(self):
        c = (self.cleaned_data.get("cislo") or "").strip()
        if not c and self.instance.pk and self.instance.stav != Faktura.Stav.KONCEPT:
            raise ValidationError("Vystavená faktura musí mít číslo.")
        if c and not re.fullmatch(r"[A-Za-z0-9/_.-]{1,30}", c):
            raise ValidationError("Číslo smí obsahovat jen písmena, číslice a znaky / - _ .")
        if c and Faktura.objects.filter(firma=self.firma, cislo=c).exclude(pk=self.instance.pk).exists():
            raise ValidationError(f"Číslo {c} už má jiná faktura.")
        return c


class PolozkaForm(forms.ModelForm):
    class Meta:
        model = Polozka
        fields = ["popis", "mnozstvi", "mj", "cena_mj", "sazba_dph"]
        widgets = {"popis": forms.Textarea(attrs={"rows": 1, "class": "popis"}),
                   "mnozstvi": forms.NumberInput(attrs={"step": "0.001", "class": "cislo"}),
                   "cena_mj": forms.NumberInput(attrs={"step": "0.01", "class": "cislo"}),
                   "mj": forms.TextInput(attrs={"class": "mj"})}


PolozkaFormSet = inlineformset_factory(Faktura, Polozka, form=PolozkaForm, extra=0, min_num=1,
                                       validate_min=True, can_delete=True)


class OdberatelForm(forms.ModelForm):
    class Meta:
        model = Odberatel
        fields = ["ico", "nazev", "dic", "ulice", "mesto", "psc", "zeme", "email", "splatnost_dni",
                  "poznamka", "aktivni"]
        widgets = {"poznamka": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, firma, **kwargs):
        self.firma = firma
        super().__init__(*args, **kwargs)

    def clean_ico(self):
        ico = self.cleaned_data.get("ico", "").strip()
        if not ico:
            return ""
        ico = ico_normalizuj(ico)
        if not ico_platne(ico):
            raise ValidationError("Neplatné IČO (nesedí kontrolní číslice).")
        duplicita = Odberatel.objects.filter(firma=self.firma, ico=ico).exclude(pk=self.instance.pk)
        if duplicita.exists():
            raise ValidationError(f"Odběratel s tímto IČO už existuje: {duplicita.first()}.")
        return ico

    def clean_dic(self):
        return self.cleaned_data.get("dic", "").replace(" ", "").upper()


class FakturacniUdajeForm(forms.ModelForm):
    class Meta:
        model = FakturacniUdaje
        exclude = ["firma"]
        widgets = {"text_emailu": forms.Textarea(attrs={"rows": 6})}

    def clean_ico(self):
        ico = ico_normalizuj(self.cleaned_data["ico"])
        if not ico_platne(ico):
            raise ValidationError("Neplatné IČO.")
        return ico

    def clean_cislo_uctu(self):
        u = self.cleaned_data["cislo_uctu"].replace(" ", "")
        if not ucet_platny(u):
            raise ValidationError("Neplatné číslo účtu (formát 123-4567890123/0100 nebo nesedí kontrolní součet).")
        return u

    def clean_iban(self):
        i = self.cleaned_data.get("iban", "").replace(" ", "").upper()
        if i and not iban_platny(i):
            raise ValidationError("Neplatný IBAN.")
        return i

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        if logo and hasattr(logo, "content_type") and logo.content_type not in ("image/png", "image/jpeg"):
            raise ValidationError("Logo nahrajte jako PNG nebo JPG.")
        if logo and getattr(logo, "size", 0) > 2 * 1024 * 1024:
            raise ValidationError("Logo může mít nejvýš 2 MB.")
        return logo


class CiselnaRadaForm(forms.ModelForm):
    pristi_cislo = forms.IntegerField(
        label="Příští číslo (letos)", required=False, min_value=1,
        help_text="Pořadové číslo příští vystavené faktury v tomto roce (např. 39 → 2026039). "
                  "Prázdné = beze změny.")

    class Meta:
        model = CiselnaRada
        fields = ["nazev", "maska", "vychozi"]

    def clean_maska(self):
        m = self.cleaned_data["maska"]
        try:
            ukazka = m.format(rok=2026, rok2="26", cislo=1)
        except (KeyError, IndexError, ValueError) as e:
            raise ValidationError(f"Neplatný formát: {e}")
        if "{cislo" not in m:
            raise ValidationError("Formát musí obsahovat {cislo}.")
        if len(ukazka) > 30:
            raise ValidationError("Číslo faktury by bylo delší než 30 znaků.")
        return m


class OdeslatForm(forms.Form):
    komu = forms.CharField(label="Komu", help_text="Víc adres oddělte čárkou.")
    predmet = forms.CharField(label="Předmět", max_length=200)
    text = forms.CharField(label="Text", widget=forms.Textarea(attrs={"rows": 8}))
    kopie_sobe = forms.BooleanField(label="Poslat kopii na e-mail firmy", required=False, initial=True)

    def clean_komu(self):
        adresy = [a.strip() for a in self.cleaned_data["komu"].replace(";", ",").split(",") if a.strip()]
        if not adresy:
            raise ValidationError("Zadejte aspoň jednu adresu.")
        pole = forms.EmailField()
        for a in adresy:
            pole.clean(a)
        return adresy


class UhrazenoForm(forms.Form):
    uhrazeno = forms.DateField(label="Uhrazeno dne", widget=DATUM)


class SablonaForm(forms.ModelForm):
    class Meta:
        model = SablonaFaktury
        fields = ["nazev", "odberatel", "rada", "forma_uhrady", "splatnost_dni", "konstantni_symbol",
                  "zakazka", "uvodni_text", "poznamka", "prenesena_dph", "perioda", "dalsi_vystaveni", "aktivni"]
        widgets = {"dalsi_vystaveni": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "uvodni_text": forms.Textarea(attrs={"rows": 2}), "poznamka": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *a, firma, **kw):
        super().__init__(*a, **kw)
        from .models import CiselnaRada, Odberatel
        self.fields["odberatel"].queryset = Odberatel.objects.filter(firma=firma, aktivni=True)
        self.fields["rada"].queryset = CiselnaRada.objects.filter(firma=firma)
        self.fields["rada"].empty_label = "výchozí řada"
        self.fields["perioda"].help_text = "Automatické vystavování připravujeme – zatím jen pro přehled."
        self.firma = firma

    def clean_nazev(self):
        n = self.cleaned_data["nazev"].strip()
        dupl = SablonaFaktury.objects.filter(firma=self.firma, nazev=n).exclude(pk=self.instance.pk)
        if dupl.exists():
            raise forms.ValidationError("Šablona s tímto názvem už existuje.")
        return n
