from django.db import models
from django.utils import timezone

from core.models import Firma


def _slozka_firmy(firma):
    return firma.flexi_kod if firma else "nezarazeno"


def cesta_eml(instance, filename):
    return f"ingest/{_slozka_firmy(instance.firma)}/{timezone.now():%Y/%m}/zpravy/{filename}"


def cesta_prilohy(instance, filename):
    return f"ingest/{_slozka_firmy(instance.firma)}/{timezone.now():%Y/%m}/prilohy/{filename}"


class PrijataZprava(models.Model):
    """Jeden e-mail stažený ze schránky office-ingest. Originál (.eml) se ukládá celý."""

    class Stav(models.TextChoices):
        PRIJATO = "prijato", "Přijato – čeká na vytěžení"
        BEZ_PRILOH = "bez_priloh", "Bez použitelné přílohy"
        NEZARAZENO = "nezarazeno", "Nezařazeno – neznámá firma"

    firma = models.ForeignKey(Firma, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    message_id = models.CharField("Message-ID", max_length=998, unique=True)
    odesilatel = models.CharField("od", max_length=500, blank=True)
    prijemce = models.CharField("původní příjemce", max_length=254, blank=True,
                                help_text="Adresa, podle které byla zpráva přiřazena firmě.")
    predmet = models.CharField("předmět", max_length=500, blank=True)
    datum = models.DateTimeField("odesláno", null=True, blank=True)
    prijato = models.DateTimeField("staženo", auto_now_add=True)
    stav = models.CharField(max_length=20, choices=Stav.choices, default=Stav.PRIJATO, db_index=True)
    eml = models.FileField("originál", upload_to=cesta_eml, max_length=300)

    class Meta:
        verbose_name = "přijatá zpráva"
        verbose_name_plural = "přijaté zprávy"
        ordering = ["-prijato"]

    def __str__(self):
        return self.predmet or self.message_id


class Priloha(models.Model):
    class Typ(models.TextChoices):
        PDF = "pdf", "PDF"
        ISDOC = "isdoc", "ISDOC"
        XML = "xml", "XML"

    zprava = models.ForeignKey(PrijataZprava, on_delete=models.CASCADE, related_name="prilohy")
    firma = models.ForeignKey(Firma, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    nazev = models.CharField("název souboru", max_length=255)
    content_type = models.CharField(max_length=100, blank=True)
    typ = models.CharField(max_length=10, choices=Typ.choices)
    velikost = models.PositiveIntegerField("velikost (B)")
    sha256 = models.CharField(max_length=64, db_index=True)
    duplicita = models.BooleanField(
        default=False, help_text="Stejný soubor už pro tuto firmu dříve přišel.",
    )
    soubor = models.FileField(upload_to=cesta_prilohy, max_length=300)

    class Meta:
        verbose_name = "příloha"
        verbose_name_plural = "přílohy"

    def __str__(self):
        return self.nazev
