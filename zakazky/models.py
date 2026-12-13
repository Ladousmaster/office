from django.db import models

from core.models import FiremniModel


class Zakazka(FiremniModel):
    class Stav(models.TextChoices):
        PRIPRAVA = "priprava", "V přípravě (nabídka)"
        ROZPRACOVANA = "rozpracovana", "Rozpracovaná"
        DOKONCENA = "dokoncena", "Dokončená"
        UZAVRENA = "uzavrena", "Uzavřená"
        ZRUSENA = "zrusena", "Zrušená"

    OTEVRENE = [Stav.PRIPRAVA, Stav.ROZPRACOVANA, Stav.DOKONCENA]

    kod = models.CharField("kód", max_length=30)
    nazev = models.CharField("název", max_length=200)
    odberatel = models.ForeignKey("faktury.Odberatel", on_delete=models.PROTECT, null=True, blank=True,
                                  related_name="zakazky", verbose_name="zákazník")
    stav = models.CharField(max_length=15, choices=Stav.choices, default=Stav.ROZPRACOVANA, db_index=True)
    zahajeni = models.DateField("zahájení", null=True, blank=True)
    ukonceni = models.DateField("ukončení / termín", null=True, blank=True)
    rozpocet = models.DecimalField("rozpočet – cena pro zákazníka bez DPH", max_digits=14, decimal_places=2,
                                   null=True, blank=True)
    rozpocet_naklady = models.DecimalField("plánované náklady bez DPH", max_digits=14, decimal_places=2,
                                           null=True, blank=True)
    flexi_kod = models.CharField("kód zakázky v ABŘE", max_length=30, blank=True,
                                 help_text="Přijaté faktury přiřazené k zakázce se zapíší do ABRY s touto zakázkou.")
    poznamka = models.TextField("poznámka", blank=True)
    vytvoril = models.ForeignKey("core.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    vytvoreno = models.DateTimeField(auto_now_add=True)
    zmeneno = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "zakázka"
        verbose_name_plural = "zakázky"
        ordering = ["-vytvoreno"]
        constraints = [models.UniqueConstraint(fields=["firma", "kod"], name="uniq_zakazka_kod")]

    def __str__(self):
        return f"{self.kod} – {self.nazev}"

    @property
    def otevrena(self):
        return self.stav in self.OTEVRENE
