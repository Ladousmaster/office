from django import forms

from faktury.cesko import iban_platny, ico_normalizuj, ico_platne, ucet_platny

from .models import PrijatyDoklad, TypDokladu

DATUM = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class DokladForm(forms.ModelForm):
    class Meta:
        model = PrijatyDoklad
        fields = ["typ_dokladu", "dodavatel_nazev", "dodavatel_ico", "dodavatel_dic",
                  "cislo_dokladu", "variabilni_symbol", "konstantni_symbol",
                  "datum_vystaveni", "duzp", "datum_splatnosti", "mena", "prenesena",
                  "zaklad_zakl", "dph_zakl", "zaklad_sniz", "dph_sniz", "zaklad_osv", "zalohy", "k_uhrade",
                  "cislo_uctu", "iban", "popis", "zakazka", "poznamka"]
        widgets = {"datum_vystaveni": DATUM, "duzp": DATUM, "datum_splatnosti": DATUM,
                   "poznamka": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *a, firma, **kw):
        super().__init__(*a, **kw)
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

    def clean_variabilni_symbol(self):
        vs = self.cleaned_data["variabilni_symbol"].strip()
        if vs and not vs.isdigit():
            raise forms.ValidationError("VS smí obsahovat jen číslice.")
        return vs


class RucneZapsanoForm(forms.Form):
    flexi_kod = forms.CharField(label="Číslo dokladu v ABRĚ", max_length=40)
