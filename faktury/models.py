from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import Firma, FiremniModel

from .cesko import iban_z_uctu, zaokrouhli


class FakturacniUdaje(models.Model):
    """Údaje dodavatele na fakturách – jedna sada pro firmu."""

    firma = models.OneToOneField(Firma, on_delete=models.CASCADE, related_name="fakturacni_udaje")
    nazev = models.CharField("obchodní název", max_length=200)
    ulice = models.CharField("ulice a číslo", max_length=200)
    mesto = models.CharField("obec", max_length=100)
    psc = models.CharField("PSČ", max_length=10)
    ico = models.CharField("IČO", max_length=12)
    dic = models.CharField("DIČ", max_length=14, blank=True)
    platce_dph = models.BooleanField("plátce DPH", default=True)
    zapis = models.CharField("zápis v rejstříku", max_length=200, blank=True,
                             help_text="Např. „C 123456 vedená u Městského soudu v Praze“.")
    cislo_uctu = models.CharField("číslo účtu", max_length=30, help_text="Ve tvaru 123-4567890123/0100")
    iban = models.CharField("IBAN", max_length=34, blank=True, help_text="Prázdné = dopočítá se z čísla účtu.")
    swift = models.CharField("SWIFT/BIC", max_length=11, blank=True)
    email = models.EmailField("e-mail", blank=True, help_text="Odesílatel faktur a adresa pro odpovědi.")
    telefon = models.CharField("telefon", max_length=30, blank=True)
    web = models.CharField("web", max_length=100, blank=True)
    logo = models.FileField("logo (PNG)", upload_to="loga/", blank=True)
    splatnost_dni = models.PositiveSmallIntegerField("výchozí splatnost (dny)", default=14)
    vystavil = models.CharField("vystavil (jméno na faktuře)", max_length=100, blank=True)
    text_emailu = models.TextField(
        "text e-mailu s fakturou", blank=True,
        default="Dobrý den,\n\nv příloze zasíláme fakturu č. {cislo} na částku {castka} se splatností {splatnost}.\n\nS pozdravem\n{firma}",
        help_text="Zástupné symboly: {cislo}, {castka}, {splatnost}, {firma}.")

    class Meta:
        verbose_name = "fakturační údaje"
        verbose_name_plural = "fakturační údaje"

    def __str__(self):
        return self.nazev

    @property
    def iban_platby(self) -> str:
        return (self.iban or iban_z_uctu(self.cislo_uctu)).replace(" ", "")

    def snapshot(self) -> dict:
        return {
            "nazev": self.nazev, "ulice": self.ulice, "mesto": self.mesto, "psc": self.psc,
            "ico": self.ico, "dic": self.dic, "platce_dph": self.platce_dph, "zapis": self.zapis,
            "email": self.email, "telefon": self.telefon, "web": self.web,
            "cislo_uctu": self.cislo_uctu, "iban": self.iban_platby, "swift": self.swift,
        }


class Odberatel(FiremniModel):
    nazev = models.CharField("název / jméno", max_length=200)
    ico = models.CharField("IČO", max_length=12, blank=True)
    dic = models.CharField("DIČ", max_length=14, blank=True)
    ulice = models.CharField("ulice a číslo", max_length=200, blank=True)
    mesto = models.CharField("obec", max_length=100, blank=True)
    psc = models.CharField("PSČ", max_length=10, blank=True)
    zeme = models.CharField("země", max_length=60, default="Česká republika")
    email = models.EmailField("e-mail pro faktury", blank=True)
    splatnost_dni = models.PositiveSmallIntegerField("splatnost (dny)", null=True, blank=True,
                                                     help_text="Prázdné = výchozí splatnost firmy.")
    poznamka = models.TextField("poznámka", blank=True)
    aktivni = models.BooleanField("aktivní", default=True)
    flexi_kod = models.CharField("kód v adresáři ABRY", max_length=30, blank=True, db_index=True,
                                 help_text="Vyplní synchronizace s ABRA Flexi.")

    class Meta:
        verbose_name = "odběratel"
        verbose_name_plural = "odběratelé"
        ordering = ["nazev"]
        constraints = [models.UniqueConstraint(fields=["firma", "ico"], condition=~models.Q(ico=""),
                                               name="uniq_odberatel_ico")]

    def __str__(self):
        return self.nazev

    def snapshot(self) -> dict:
        return {"nazev": self.nazev, "ico": self.ico, "dic": self.dic, "ulice": self.ulice,
                "mesto": self.mesto, "psc": self.psc, "zeme": self.zeme}


class CiselnaRada(FiremniModel):
    nazev = models.CharField("název", max_length=60, default="Faktury vydané")
    maska = models.CharField(
        "formát čísla", max_length=40, default="{rok}{cislo:04d}",
        help_text="Proměnné: {rok} (2026), {rok2} (26), {cislo}. Např. {rok}{cislo:04d} → 20260001, "
                  "FV{rok2}{cislo:03d} → FV26001.")
    vychozi = models.BooleanField("výchozí", default=True)

    class Meta:
        verbose_name = "číselná řada"
        verbose_name_plural = "číselné řady"

    def __str__(self):
        return self.nazev

    def formatuj(self, rok: int, cislo: int) -> str:
        return self.maska.format(rok=rok, rok2=f"{rok % 100:02d}", cislo=cislo)


class CiselnaRadaRok(models.Model):
    """Počítadlo řady pro jeden rok. Zamyká se (SELECT … FOR UPDATE) při vystavení."""

    rada = models.ForeignKey(CiselnaRada, on_delete=models.CASCADE, related_name="roky")
    rok = models.PositiveSmallIntegerField()
    posledni = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["rada", "rok"], name="uniq_rada_rok")]


class Faktura(FiremniModel):
    class Stav(models.TextChoices):
        KONCEPT = "koncept", "Koncept"
        VYSTAVENA = "vystavena", "Vystavená"
        ODESLANA = "odeslana", "Odeslaná"
        UHRAZENA = "uhrazena", "Uhrazená"
        STORNO = "storno", "Stornovaná"

    class Uhrada(models.TextChoices):
        PREVOD = "prevod", "Převodem"
        HOTOVE = "hotove", "Hotově"
        KARTA = "karta", "Kartou"
        ZAPOCET = "zapocet", "Zápočtem"

    NEUHRAZENE = [Stav.VYSTAVENA, Stav.ODESLANA]

    rada = models.ForeignKey(CiselnaRada, on_delete=models.PROTECT, verbose_name="číselná řada")
    cislo = models.CharField("číslo", max_length=30, blank=True, db_index=True)
    stav = models.CharField(max_length=12, choices=Stav.choices, default=Stav.KONCEPT, db_index=True)
    odberatel = models.ForeignKey(Odberatel, on_delete=models.PROTECT, related_name="faktury")

    datum_vystaveni = models.DateField("datum vystavení", default=timezone.localdate)
    duzp = models.DateField("DUZP", default=timezone.localdate)
    datum_splatnosti = models.DateField("datum splatnosti")
    forma_uhrady = models.CharField("forma úhrady", max_length=10, choices=Uhrada.choices, default=Uhrada.PREVOD)
    variabilni_symbol = models.CharField("variabilní symbol", max_length=10, blank=True,
                                         help_text="Prázdné = číslice z čísla faktury.")
    konstantni_symbol = models.CharField("konstantní symbol", max_length=4, blank=True)
    prenesena_dph = models.BooleanField("přenesená daňová povinnost (§ 92a)", default=False)
    zakazka = models.CharField("zakázka / objednávka", max_length=100, blank=True)
    evid_zakazka = models.ForeignKey("zakazky.Zakazka", on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="faktury_vydane", verbose_name="zakázka (evidence)")
    uvodni_text = models.TextField("úvodní text", blank=True)
    poznamka = models.TextField("poznámka na faktuře", blank=True)

    # součty – přepočítávají se při uložení položek
    celkem_bez_dph = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal(0))
    celkem_dph = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal(0))
    celkem = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal(0))

    # zmrazené údaje v okamžiku vystavení (faktura se nesmí měnit se změnou adresáře)
    dodavatel_udaje = models.JSONField(default=dict, blank=True)
    odberatel_udaje = models.JSONField(default=dict, blank=True)
    pdf = models.FileField(upload_to="faktury/%Y/", blank=True)

    vystaveno = models.DateTimeField(null=True, blank=True)
    odeslano = models.DateTimeField(null=True, blank=True)
    odeslano_komu = models.CharField(max_length=300, blank=True)
    uhrazeno = models.DateField("uhrazeno dne", null=True, blank=True)
    vytvoril = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    vytvoreno = models.DateTimeField(auto_now_add=True)
    zmeneno = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "vydaná faktura"
        verbose_name_plural = "vydané faktury"
        ordering = ["-datum_vystaveni", "-cislo"]
        constraints = [models.UniqueConstraint(fields=["firma", "cislo"], condition=~models.Q(cislo=""),
                                               name="uniq_faktura_cislo")]

    def __str__(self):
        return self.cislo or f"koncept #{self.pk}"

    @property
    def upravitelna(self) -> bool:
        """Koncept – lze vystavit i smazat."""
        return self.stav == self.Stav.KONCEPT

    @property
    def lze_upravit(self) -> bool:
        """Úprava obsahu: koncept, a v režimu bez ABRY i vystavená/odeslaná (PDF se přegeneruje)."""
        return self.stav in (self.Stav.KONCEPT, self.Stav.VYSTAVENA, self.Stav.ODESLANA)

    @property
    def po_splatnosti(self) -> bool:
        return self.stav in self.NEUHRAZENE and self.datum_splatnosti < timezone.localdate()

    def platce(self) -> bool:
        if self.dodavatel_udaje:
            return self.dodavatel_udaje.get("platce_dph", True)
        u = getattr(self.firma, "fakturacni_udaje", None)
        return u.platce_dph if u else True

    def rozpis_dph(self) -> list[dict]:
        """DPH se počítá ze součtu základů za každou sazbu (rekapitulace)."""
        platce = self.platce()
        souhrn: dict[Decimal, Decimal] = {}
        for p in self.polozky.all():
            sazba = p.sazba_dph if platce else Decimal(0)
            souhrn[sazba] = souhrn.get(sazba, Decimal(0)) + p.zaklad
        vysledek = []
        for sazba, zaklad in sorted(souhrn.items(), reverse=True):
            dph = Decimal(0) if (self.prenesena_dph or not platce) else zaokrouhli(zaklad * sazba / 100)
            vysledek.append({"sazba": sazba, "zaklad": zaklad, "dph": dph, "celkem": zaklad + dph})
        return vysledek

    def prepocitej(self, ulozit=True):
        r = self.rozpis_dph()
        self.celkem_bez_dph = sum((x["zaklad"] for x in r), Decimal(0))
        self.celkem_dph = sum((x["dph"] for x in r), Decimal(0))
        self.celkem = self.celkem_bez_dph + self.celkem_dph
        if ulozit:
            self.save(update_fields=["celkem_bez_dph", "celkem_dph", "celkem", "zmeneno"])


class Polozka(models.Model):
    SAZBY = [(Decimal("21.00"), "21 %"), (Decimal("12.00"), "12 %"), (Decimal("0.00"), "0 %")]  # .00 = stejně jako z DB

    faktura = models.ForeignKey(Faktura, on_delete=models.CASCADE, related_name="polozky")
    poradi = models.PositiveSmallIntegerField(default=0)
    popis = models.TextField("popis")
    mnozstvi = models.DecimalField("množství", max_digits=12, decimal_places=3, default=Decimal(1))
    mj = models.CharField("MJ", max_length=10, blank=True, default="ks")
    cena_mj = models.DecimalField("cena za MJ", max_digits=14, decimal_places=2)
    sazba_dph = models.DecimalField("DPH %", max_digits=5, decimal_places=2, choices=SAZBY, default=Decimal("21.00"))

    class Meta:
        verbose_name = "položka"
        verbose_name_plural = "položky"
        ordering = ["poradi", "pk"]

    @property
    def zaklad(self) -> Decimal:
        return zaokrouhli((self.mnozstvi or 0) * (self.cena_mj or 0))


class SablonaFaktury(FiremniModel):
    """
    Šablona pro opakované faktury: odběratel, položky, texty. V textech a popisech položek lze použít
    {mesic} {rok} {minuly_mesic} {minuly_rok} {ctvrtleti} – dosadí se podle data vystavení nové faktury.
    Perioda + další vystavení jsou připravené pro periodické faktury.
    """

    class Perioda(models.TextChoices):
        ZADNA = "", "jen ručně"
        MESIC = "mesic", "měsíčně"
        CTVRTLETI = "ctvrtleti", "čtvrtletně"
        ROK = "rok", "ročně"

    nazev = models.CharField("název šablony", max_length=100)
    odberatel = models.ForeignKey(Odberatel, on_delete=models.PROTECT, related_name="sablony")
    rada = models.ForeignKey(CiselnaRada, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="číselná řada")
    forma_uhrady = models.CharField("forma úhrady", max_length=10, choices=Faktura.Uhrada.choices,
                                    default=Faktura.Uhrada.PREVOD)
    splatnost_dni = models.PositiveSmallIntegerField("splatnost (dny)", null=True, blank=True,
                                                     help_text="Prázdné = podle odběratele / firmy.")
    konstantni_symbol = models.CharField("konstantní symbol", max_length=4, blank=True)
    prenesena_dph = models.BooleanField("přenesená daňová povinnost (§ 92a)", default=False)
    zakazka = models.CharField("zakázka / objednávka", max_length=100, blank=True)
    uvodni_text = models.TextField("úvodní text", blank=True)
    poznamka = models.TextField("poznámka na faktuře", blank=True)
    polozky = models.JSONField("položky", default=list)
    perioda = models.CharField("opakování", max_length=10, choices=Perioda.choices, default="", blank=True)
    dalsi_vystaveni = models.DateField("další vystavení", null=True, blank=True)
    aktivni = models.BooleanField("aktivní", default=True)
    naposledy_pouzito = models.DateTimeField(null=True, blank=True)
    vytvoril = models.ForeignKey("core.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    vytvoreno = models.DateTimeField(auto_now_add=True)
    zmeneno = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "šablona faktury"
        verbose_name_plural = "šablony faktur"
        ordering = ["nazev"]
        constraints = [models.UniqueConstraint(fields=["firma", "nazev"], name="uniq_sablona_nazev")]

    def __str__(self):
        return self.nazev

    @property
    def celkem_bez_dph(self):
        return sum(Decimal(p.get("mnozstvi") or 0) * Decimal(p.get("cena_mj") or 0) for p in self.polozky)
