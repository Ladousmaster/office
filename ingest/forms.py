from django import forms

from faktury.cesko import iban_platny, ico_normalizuj, ico_platne, ucet_platny

from .models import DuveryhodnyDodavatel, PrijatyDoklad, TypDokladu

DATUM = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class DokladForm(forms.ModelForm):
    class Meta:
        model = PrijatyDoklad
        fields = ["typ_dokladu", "dodavatel_nazev", "dodavatel_ico", "dodavatel_dic",
                  "cislo_dokladu", "variabilni_symbol", "konstantni_symbol",
                  "datum_vystaveni", "duzp", "datum_splatnosti", "mena", "prenesena",
                  "zaklad_zakl", "dph_zakl", "zaklad_sniz", "dph_sniz", "zaklad_osv", "zalohy", "k_uhrade",
                  "cislo_uctu", "iban", "popis", "evid_zakazka", "zakazka", "poznamka"]
        widgets = {"datum_vystaveni": DATUM, "duzp": DATUM, "datum_splatnosti": DATUM,
                   "poznamka": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *a, firma, **kw):
        super().__init__(*a, **kw)
        if firma.ma_modul("zakazky"):
            from django.db.models import Q
            from zakazky.models import Zakazka
            self.fields["evid_zakazka"].queryset = Zakazka.objects.filter(firma=firma).filter(
                Q(stav__in=Zakazka.OTEVRENE) | Q(pk=self.instance.evid_zakazka_id or 0))
            self.fields["evid_zakazka"].empty_label = "— bez zakázky —"
            if firma.flexi_kod:
                self.fields["zakazka"].help_text = "Doplní se z vybrané zakázky."
        else:
            del self.fields["evid_zakazka"]
        self.fields["typ_dokladu"].queryset = TypDokladu.objects.filter(firma=firma, aktivni=True)
        self.fields["typ_dokladu"].empty_label = "— vyberte —"
        for n in ("zaklad_zakl", "dph_zakl", "zaklad_sniz", "dph_sniz", "zaklad_osv", "zalohy", "k_uhrade"):
            self.fields[n].widget.attrs.update({"step": "0.01", "inputmode": "decimal"})

    def clean_dodavatel_ico(self):
        ico = ico_normalizuj(self.cleaned_data["dodavatel_ico"])
        if ico and not ico_platne(ico):
            raise forms.ValidationError("Neplatné IČO (kontrolní součet).")
        return ico

    def clean_cislo_uctu(self):
        u = self.cleaned_data["cislo_uctu"].replace(" ", "")
        if u and not ucet_platny(u):
            raise forms.ValidationError("Neplatné číslo účtu (kontrolní součet).")
        return u

    def clean_iban(self):
        i = self.cleaned_data["iban"].replace(" ", "").upper()
        if i and not iban_platny(i):
            raise forms.ValidationError("Neplatný IBAN.")
        return i

    def clean(self):
        d = super().clean()
        z = d.get("evid_zakazka")
        if z and z.flexi_kod:
            d["zakazka"] = z.flexi_kod      # do ABRY půjde kód vybrané zakázky
        return d

    def clean_variabilni_symbol(self):
        vs = self.cleaned_data["variabilni_symbol"].strip()
        if vs and not vs.isdigit():
            raise forms.ValidationError("VS smí obsahovat jen číslice.")
        return vs


class RucneZapsanoForm(forms.Form):
    flexi_kod = forms.CharField(label="Číslo dokladu v ABRĚ", max_length=40)


class DuveryhodnyForm(forms.ModelForm):
    class Meta:
        model = DuveryhodnyDodavatel
        fields = ["auto_zapis", "limit", "poznamka"]
        widgets = {"limit": forms.NumberInput(attrs={"step": "1", "placeholder": "bez limitu"})}
