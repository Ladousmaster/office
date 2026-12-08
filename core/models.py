from functools import cached_property

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models

from .moduly import VOLBY


class User(AbstractUser):
    """Vlastní model uživatele – založený hned na začátku, později se už měnit nedá."""

    class Meta:
        verbose_name = "uživatel"
        verbose_name_plural = "uživatelé"

    def firmy(self):
        if self.is_superuser:
            return Firma.objects.filter(aktivni=True)
        return Firma.objects.filter(clenstvi__uzivatel=self, aktivni=True).distinct()

    def role_ve_firme(self, firma):
        if self.is_superuser:
            return Clenstvi.Role.ADMIN
        c = self.clenstvi.filter(firma=firma).first()
        return c.role if c else None


class Firma(models.Model):
    nazev = models.CharField("název", max_length=200)
    ico = models.CharField("IČO", max_length=12, blank=True)
    dic = models.CharField("DIČ", max_length=14, blank=True)
    flexi_kod = models.CharField(
        "kód firmy ve Flexi", max_length=100, blank=True,
        help_text="Část URL /c/<kod>/, např. rudolf___services_s_r_o_. Prázdné = firma bez ABRA Flexi.",
    )
    email_faktury = models.EmailField(
        "e-mail pro přijaté faktury", blank=True,
        help_text="Podle adresy příjemce se faktura přiřadí firmě.",
    )
    aktivni = models.BooleanField("aktivní", default=True)
    vytvoreno = models.DateTimeField(auto_now_add=True)

    vytvoreno = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "firma"
        verbose_name_plural = "firmy"
        ordering = ["nazev"]
        constraints = [models.UniqueConstraint(fields=["flexi_kod"], condition=~models.Q(flexi_kod=""),
                                               name="uniq_firma_flexi_kod")]

    def __str__(self):
        return self.nazev

    @cached_property
    def aktivni_moduly(self) -> set[str]:
        return set(self.moduly.filter(aktivni=True).values_list("kod", flat=True))

    def ma_modul(self, kod: str) -> bool:
        return kod in self.aktivni_moduly


class FirmaModul(models.Model):
    """Které moduly má firma zapnuté – přiděluje superuser."""

    firma = models.ForeignKey(Firma, on_delete=models.CASCADE, related_name="moduly")
    kod = models.CharField("modul", max_length=30, choices=VOLBY)
    aktivni = models.BooleanField("aktivní", default=True)
    od = models.DateField("aktivní od", auto_now_add=True)

    class Meta:
        verbose_name = "modul firmy"
        verbose_name_plural = "moduly firmy"
        constraints = [models.UniqueConstraint(fields=["firma", "kod"], name="uniq_firma_modul")]

    def __str__(self):
        return f"{self.firma} – {self.get_kod_display()}"


class Clenstvi(models.Model):
    class Role(models.TextChoices):
        ADMIN = "admin", "Správce firmy"
        UCETNI = "ucetni", "Účetní / schvalování"
        CTENI = "cteni", "Jen čtení"

    uzivatel = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="clenstvi")
    firma = models.ForeignKey(Firma, on_delete=models.CASCADE, related_name="clenstvi")
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.UCETNI)

    class Meta:
        verbose_name = "členství"
        verbose_name_plural = "členství"
        constraints = [
            models.UniqueConstraint(fields=["uzivatel", "firma"], name="uniq_clenstvi_uzivatel_firma"),
        ]

    def __str__(self):
        return f"{self.uzivatel} → {self.firma} ({self.get_role_display()})"


class FiremniModel(models.Model):
    """
    Základ pro všechny modely, které patří jedné firmě (faktury, doklady…).
    Každý modul dědí od tohoto, takže firma_id je všude a nikdo na ni nezapomene.
    """

    firma = models.ForeignKey(Firma, on_delete=models.PROTECT, related_name="+")

    class Meta:
        abstract = True
