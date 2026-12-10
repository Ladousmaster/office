from django.db import models

from core.models import FiremniModel


class FlexiAdresa(FiremniModel):
    """Kopie adresáře z ABRA Flexi (jen čtení, přepisuje se synchronizací). Slouží ke kontrolám a párování."""
    kod = models.CharField("kód v ABŘE", max_length=30)
    nazev = models.CharField("název", max_length=255)
    ico = models.CharField("IČO", max_length=12, blank=True, db_index=True)
    dic = models.CharField("DIČ", max_length=20, blank=True)
    typ_vztahu = models.CharField("typ vztahu", max_length=60, blank=True)
    platce_dph = models.BooleanField("plátce DPH", default=False)
    nespolehlivy = models.BooleanField("nespolehlivý plátce", default=False)
    zruseno = models.BooleanField("zrušeno v ABŘE", default=False)
    aktualizovano = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "adresa z ABRY"
        verbose_name_plural = "adresář z ABRY"
        ordering = ["nazev"]
        constraints = [models.UniqueConstraint(fields=["firma", "kod"], name="uniq_flexiadresa_kod")]

    def __str__(self):
        return f"{self.kod} – {self.nazev}"

    @property
    def je_odberatel(self):
        return "odber" in self.typ_vztahu.lower()


class FlexiUcet(models.Model):
    """Bankovní účet partnera z ABRY – pro kontrolu účtu na přijaté faktuře."""
    adresa = models.ForeignKey(FlexiAdresa, on_delete=models.CASCADE, related_name="ucty")
    ucet = models.CharField("číslo účtu", max_length=40, blank=True)
    iban = models.CharField("IBAN", max_length=34, blank=True, db_index=True)
    zverejneny = models.BooleanField("zveřejněný v registru DPH", default=False)

    class Meta:
        verbose_name = "bankovní účet z ABRY"
        verbose_name_plural = "bankovní účty z ABRY"

    def __str__(self):
        return self.ucet or self.iban
