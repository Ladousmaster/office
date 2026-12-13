from django.db import models
from django.utils import timezone

from core.models import Firma, FiremniModel


def _slozka_firmy(firma):
    if not firma:
        return "nezarazeno"
    return firma.flexi_kod or f"firma-{firma.pk}"


def cesta_eml(instance, filename):
    return f"ingest/{_slozka_firmy(instance.firma)}/{timezone.now():%Y/%m}/zpravy/{filename}"


def cesta_prilohy(instance, filename):
    return f"ingest/{_slozka_firmy(instance.firma)}/{timezone.now():%Y/%m}/prilohy/{filename}"


class PrijataZprava(models.Model):
    """Jeden e-mail stažený ze schránky office-ingest. Originál (.eml) se ukládá celý."""

    class Stav(models.TextChoices):
        PRIJATO = "prijato", "Přijato – čeká na vytěžení"
        VYTEZENO = "vytezeno", "Vytěženo"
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


def druh_z_isdoc(typ: str) -> str:
    t = (typ or "").lower()
    if "záloze" in t and "opravný" not in t:
        return "zdd"
    if "zálohová" in t:
        return "zalohFaktura"
    if "opravný" in t or "dobropis" in t or "vrubopis" in t:
        return "dobropis"
    return "faktura"


class TypDokladu(FiremniModel):
    """Typ přijaté faktury v ABRA Flexi (typ-faktury-prijate), např. FAP – faktura přijatá, FAPS – služby."""
    class Druh(models.TextChoices):
        FAKTURA = "faktura", "faktura"
        ZALOHA = "zalohFaktura", "zálohová faktura"
        ZDD = "zdd", "daňový doklad k záloze"
        DOBROPIS = "dobropis", "opravný doklad"

    kod = models.CharField("kód ve Flexi", max_length=20)
    nazev = models.CharField("název", max_length=100)
    druh = models.CharField("druh dokladu", max_length=20, choices=Druh.choices, default=Druh.FAKTURA)
    vychozi = models.BooleanField("výchozí", default=False)
    aktivni = models.BooleanField("aktivní", default=True)

    class Meta:
        verbose_name = "typ přijaté faktury"
        verbose_name_plural = "typy přijatých faktur"
        ordering = ["-vychozi", "kod"]
        constraints = [models.UniqueConstraint(fields=["firma", "kod"], name="uniq_typdokladu_kod")]

    def __str__(self):
        return f"{self.kod} – {self.nazev}"


class PrijatyDoklad(FiremniModel):
    """Jedna vytěžená přijatá faktura. Zdrojová data (puvodni) se nemění, opravy jdou do polí."""

    class Stav(models.TextChoices):
        KE_KONTROLE = "kontrola", "Ke kontrole"
        SCHVALENO = "schvaleno", "Schváleno – čeká na zápis"
        ZAPSANO = "zapsano", "Zapsáno v ABRA"
        CHYBA = "chyba", "Chyba zápisu"
        ZAMITNUTO = "zamitnuto", "Zamítnuto"

    zprava = models.ForeignKey(PrijataZprava, on_delete=models.PROTECT, related_name="doklady")
    priloha = models.ForeignKey(Priloha, on_delete=models.PROTECT, null=True, blank=True, related_name="+",
                                verbose_name="PDF dokladu")
    stav = models.CharField(max_length=12, choices=Stav.choices, default=Stav.KE_KONTROLE, db_index=True)
    zdroj = models.CharField("vytěženo z", max_length=30, blank=True)
    typ_isdoc = models.CharField("druh dokladu", max_length=80, blank=True)
    typ_dokladu = models.ForeignKey(TypDokladu, on_delete=models.PROTECT, null=True, blank=True,
                                    verbose_name="typ dokladu (ABRA)")

    dodavatel_nazev = models.CharField("dodavatel", max_length=255, blank=True)
    dodavatel_ico = models.CharField("IČO", max_length=12, blank=True, db_index=True)
    dodavatel_dic = models.CharField("DIČ", max_length=14, blank=True)
    cislo_dokladu = models.CharField("číslo dokladu dodavatele", max_length=40, blank=True)
    variabilni_symbol = models.CharField("VS", max_length=10, blank=True)
    konstantni_symbol = models.CharField("KS", max_length=10, blank=True)
    datum_vystaveni = models.DateField("vystaveno", null=True, blank=True)
    duzp = models.DateField("DUZP", null=True, blank=True)
    datum_splatnosti = models.DateField("splatnost", null=True, blank=True)
    mena = models.CharField("měna", max_length=3, default="CZK")
    prenesena = models.BooleanField("přenesená daňová povinnost", default=False)

    zaklad_zakl = models.DecimalField("základ 21 %", max_digits=14, decimal_places=2, default=0)
    dph_zakl = models.DecimalField("DPH 21 %", max_digits=14, decimal_places=2, default=0)
    zaklad_sniz = models.DecimalField("základ 12 %", max_digits=14, decimal_places=2, default=0)
    dph_sniz = models.DecimalField("DPH 12 %", max_digits=14, decimal_places=2, default=0)
    zaklad_osv = models.DecimalField("osvobozeno / 0 %", max_digits=14, decimal_places=2, default=0)
    zalohy = models.DecimalField("odečtené zálohy", max_digits=14, decimal_places=2, default=0)
    k_uhrade = models.DecimalField("k úhradě", max_digits=14, decimal_places=2, null=True, blank=True)

    cislo_uctu = models.CharField("účet dodavatele", max_length=40, blank=True)
    iban = models.CharField("IBAN", max_length=34, blank=True)
    popis = models.CharField("popis", max_length=255, blank=True,
                             help_text="Text dokladu v ABRĚ (co se nakupovalo).")
    zakazka = models.CharField("zakázka (kód ve Flexi)", max_length=40, blank=True)
    evid_zakazka = models.ForeignKey("zakazky.Zakazka", on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="doklady_prijate", verbose_name="zakázka")
    reference = models.CharField("objednávka / reference", max_length=255, blank=True)
    poznamka = models.TextField("interní poznámka", blank=True)

    polozky = models.JSONField("položky", default=list, blank=True)
    puvodni = models.JSONField("vytěžená data (originál)", default=dict, blank=True)
    kontroly = models.JSONField(default=list, blank=True)

    automaticky = models.BooleanField("zapsáno automaticky", default=False)
    flexi_id = models.CharField("ID ve Flexi", max_length=20, blank=True)
    flexi_kod = models.CharField("číslo dokladu v ABRĚ", max_length=40, blank=True)
    zapsano = models.DateTimeField("zapsáno", null=True, blank=True)
    zapsal = models.ForeignKey("core.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    chyba = models.TextField("chyba zápisu", blank=True)

    vytvoreno = models.DateTimeField(auto_now_add=True)
    zmeneno = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "přijatý doklad"
        verbose_name_plural = "přijaté doklady"
        ordering = ["-vytvoreno"]

    def __str__(self):
        return f"{self.dodavatel_nazev or self.dodavatel_ico or '?'} {self.cislo_dokladu}"

    @property
    def druh_isdoc(self) -> str:
        """Druh dokladu podle vytěženého ISDOC (prázdné = běžná faktura)."""
        return druh_z_isdoc(self.typ_isdoc)

    @property
    def upravitelny(self):
        return self.stav in (self.Stav.KE_KONTROLE, self.Stav.CHYBA)

    @property
    def dph_celkem(self):
        return self.dph_zakl + self.dph_sniz

    @property
    def zaklad_celkem(self):
        return self.zaklad_zakl + self.zaklad_sniz + self.zaklad_osv

    @property
    def pocet_chyb(self):
        return sum(1 for k in self.kontroly if k.get("uroven") == "chyba")

    def rozpis(self) -> list[dict]:
        r = []
        for sazba, z, h in (("21", self.zaklad_zakl, self.dph_zakl), ("12", self.zaklad_sniz, self.dph_sniz),
                            ("0", self.zaklad_osv, 0)):
            if z or h:
                r.append({"sazba": sazba, "zaklad": z, "dph": h})
        return r


class DuveryhodnyDodavatel(FiremniModel):
    """Dodavatel, jehož faktury se smí zapsat do ABRY bez ručního schválení (při splnění všech pojistek)."""
    ico = models.CharField("IČO", max_length=12)
    nazev = models.CharField("název", max_length=255)
    auto_zapis = models.BooleanField("automatický zápis do ABRY", default=True)
    limit = models.DecimalField("limit k úhradě (Kč)", max_digits=14, decimal_places=2, null=True, blank=True,
                                help_text="Faktury nad limit půjdou ke kontrole. Prázdné = bez limitu.")
    poznamka = models.CharField("poznámka", max_length=255, blank=True)
    vytvoril = models.ForeignKey("core.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    vytvoreno = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "důvěryhodný dodavatel"
        verbose_name_plural = "důvěryhodní dodavatelé"
        ordering = ["nazev"]
        constraints = [models.UniqueConstraint(fields=["firma", "ico"], name="uniq_duveryhodny_ico")]

    def __str__(self):
        return f"{self.nazev} ({self.ico})"
