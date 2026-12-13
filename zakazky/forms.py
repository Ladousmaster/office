from django import forms

from .models import Zakazka

DATUM = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class ZakazkaForm(forms.ModelForm):
    class Meta:
        model = Zakazka
        fields = ["kod", "nazev", "odberatel", "stav", "zahajeni", "ukonceni", "rozpocet", "rozpocet_naklady",
                  "flexi_kod", "poznamka"]
        widgets = {"zahajeni": DATUM, "ukonceni": DATUM, "poznamka": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *a, firma, **kw):
        super().__init__(*a, **kw)
        from faktury.models import Odberatel
        self.firma = firma
        self.fields["odberatel"].queryset = Odberatel.objects.filter(firma=firma)
        if not firma.flexi_kod:
            del self.fields["flexi_kod"]
        elif self.instance.pk and self.instance.flexi_kod:
            for f in ("kod", "nazev", "flexi_kod"):
                self.fields[f].disabled = True
                self.fields[f].help_text = "Řídí ABRA – změňte v ABŘE a načtěte znovu."

    def clean_kod(self):
        k = self.cleaned_data["kod"].strip()
        if Zakazka.objects.filter(firma=self.firma, kod=k).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Zakázka s tímto kódem už existuje.")
        return k
