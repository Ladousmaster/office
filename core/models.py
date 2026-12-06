from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Vlastní model uživatele – založený hned na začátku, později se už měnit nedá."""

    class Meta:
        verbose_name = "uživatel"
        verbose_name_plural = "uživatelé"

    def firmy(self):
        return Firma.objects.filter(clenstvi__uzivatel=self, aktivni=True).distinct()


class Firma(models.Model):
    nazev = models.CharField("název", max_length=200)
    ico = models.CharField("IČO", max_length=12, blank=True)
    dic = models.CharField("DIČ", max_length=14, blank=True)
    flexi_kod = models.CharField(
        "kód firmy ve Flexi", max_length=100, unique=True,
        help_text="Část URL /c/<kod>/, např. rudolf___services_s_r_o_",
    )
    email_faktury = models.EmailField(
        "e-mail pro přijaté faktury", blank=True,
        help_text="Podle adresy příjemce se faktura přiřadí firmě.",
    )
    aktivni = models.BooleanField("aktivní", default=True)
    vytvoreno = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "firma"
        verbose_name_plural = "firmy"
        ordering = ["nazev"]

    def __str__(self):
        return self.nazev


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
