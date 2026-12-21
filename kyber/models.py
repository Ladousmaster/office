"""
Modul Kyberbezpečnost – plnění zákona č. 264/2025 Sb. (ZKB) a vyhlášky č. 410/2025 Sb.
(režim nižších povinností).
"""
from datetime import timedelta

from django.db import models
from django.utils import timezone

from core.models import FiremniModel

PRIORITY = [(1, "1 – kritická"), (2, "2 – vysoká"), (3, "3 – střední"), (4, "4 – nízká")]
STUPNE = [(1, "1 – nízký"), (2, "2 – střední"), (3, "3 – vysoký"), (4, "4 – kritický")]


def cesta_dokumentu(instance, filename):
    slozka = instance.firma.flexi_kod or f"firma-{instance.firma_id}"
    return f"kyber/{slozka}/{timezone.now():%Y}/{filename}"


def pridat_roky(d, roky=1):
    try:
        return d.replace(year=d.year + roky)
    except ValueError:                    # 29. 2.
        return d.replace(year=d.year + roky, day=28)


def konec_lhuty(d):
    """Lhůta končící v sobotu/neděli se posouvá na pracovní den (§ 40 správního řádu). Svátky neřešíme."""
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


class Osoba(FiremniModel):
    """Odpovědné osoby – nemusí mít účet v aplikaci (externí správce, technik…)."""
    jmeno = models.CharField("jméno", max_length=120)
    email = models.EmailField("e-mail", blank=True, help_text="Sem chodí upomínky.")
    role = models.CharField("role / funkce", max_length=120, blank=True)
    poverena = models.BooleanField("osoba pověřená kybernetickou bezpečností", default=False)
    vedeni = models.BooleanField("vrcholné vedení", default=False)
    administrator = models.BooleanField("administrátor", default=False)
    uzivatel = models.ForeignKey("core.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                 verbose_name="účet v aplikaci")
    aktivni = models.BooleanField("aktivní", default=True)

    class Meta:
        verbose_name = "osoba"
        verbose_name_plural = "osoby"
        ordering = ["jmeno"]

    def __str__(self):
        return self.jmeno


class Registrace(FiremniModel):
    """Údaje z rozhodnutí NÚKIB o registraci regulované služby."""

    class Rezim(models.TextChoices):
        NIZSI = "nizsi", "nižších povinností (vyhl. 410/2025)"
        VYSSI = "vyssi", "vyšších povinností (vyhl. 409/2025)"

    nazev = models.CharField("poskytovatel", max_length=200)
    ico = models.CharField("IČO", max_length=12)
    sidlo = models.CharField("sídlo", max_length=200, blank=True)
    rezim = models.CharField("režim", max_length=8, choices=Rezim.choices, default=Rezim.NIZSI)
    sluzby = models.TextField("registrované služby", help_text="Jedna služba na řádek, např. 16.1 Poskytování …")
    spisova_znacka = models.CharField("spisová značka", max_length=60, blank=True)
    cj_rozhodnuti = models.CharField("č. j. rozhodnutí", max_length=60, blank=True)
    datum_rozhodnuti = models.DateField("datum rozhodnutí", null=True, blank=True)
    cj_ohlaseni = models.CharField("č. j. ohlášení", max_length=60, blank=True)
    datum_ohlaseni = models.DateField("datum ohlášení", null=True, blank=True)
    datum_doruceni = models.DateField("datum doručení rozhodnutí", null=True, blank=True,
                                      help_text="Z datové schránky. Od něj běží všechny lhůty.")
    poznamka = models.TextField("poznámka", blank=True)
    zmeneno = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "registrace NÚKIB"
        verbose_name_plural = "registrace NÚKIB"

    def __str__(self):
        return f"{self.nazev} ({self.cj_rozhodnuti or 'bez č. j.'})"

    @property
    def lhuty(self):
        """[(popis, datum, § ZKB)] – odvozeno z doručení rozhodnutí."""
        d = self.datum_doruceni
        if not d:
            return []
        rok = konec_lhuty(pridat_roky(d))
        return [
            ("Rozklad proti rozhodnutí", konec_lhuty(d + timedelta(days=15)), "§ 152 správního řádu"),
            ("Nahlásit kontaktní a doplňující údaje", konec_lhuty(d + timedelta(days=30)), "§ 11 ZKB"),
            ("Zavést a provádět bezpečnostní opatření", rok, "§ 13 ZKB"),
            ("Začít hlásit kybernetické incidenty", rok, "§ 15 ZKB"),
        ]

    @property
    def termin_opatreni(self):
        return konec_lhuty(pridat_roky(self.datum_doruceni)) if self.datum_doruceni else None


class Dokument(FiremniModel):
    """Evidované dokumenty – rozhodnutí a osvědčení NÚKIB, bezpečnostní politika, metodiky, smlouvy…"""

    class Druh(models.TextChoices):
        ROZHODNUTI = "rozhodnuti", "Rozhodnutí o registraci"
        OSVEDCENI = "osvedceni", "Osvědčení o digitálním úkonu"
        POLITIKA = "politika", "Bezpečnostní politika / dokumentace"
        METODIKA = "metodika", "Metodika (incidenty, únosná újma…)"
        SMLOUVA = "smlouva", "Smlouva / dodatek s dodavatelem"
        PREHLED = "prehled", "Přehled opatření (podepsaný)"
        JINE = "jine", "Jiné"

    druh = models.CharField(max_length=12, choices=Druh.choices, default=Druh.JINE)
    nazev = models.CharField("název", max_length=200)
    soubor = models.FileField(upload_to=cesta_dokumentu)
    datum = models.DateField("datum dokumentu", null=True, blank=True)
    revize = models.DateField("příští revize", null=True, blank=True)
    registrace = models.ForeignKey(Registrace, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="dokumenty")
    vytezeno = models.JSONField(default=dict, blank=True)
    sha256 = models.CharField(max_length=64, blank=True, db_index=True)
    nahral = models.ForeignKey("core.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    nahrano = models.DateTimeField(auto_now_add=True)
    upomenuto = models.DateField(null=True, blank=True)

    class Meta:
        verbose_name = "dokument"
        verbose_name_plural = "dokumenty"
        ordering = ["-datum", "-nahrano"]

    def __str__(self):
        return self.nazev


class Opatreni(FiremniModel):
    """Řádek přehledu bezpečnostních opatření (příloha č. 1 vyhlášky)."""

    class Stav(models.TextChoices):
        ZAVEDENO = "zavedeno", "Zavedeno"
        PLAN = "plan", "Bude zavedeno"
        NEZAVEDENO = "nezavedeno", "Nezavedeno (s odůvodněním)"
        NEPOSOUZENO = "neposouzeno", "Neposouzeno"

    kod = models.CharField("ustanovení", max_length=20)
    oblast = models.CharField(max_length=4)
    text = models.TextField("požadavek")
    povinne = models.BooleanField("povinné minimum", default=False)
    typ = models.CharField(max_length=4, default="org")
    poradi = models.PositiveIntegerField(default=0)
    stav = models.CharField(max_length=12, choices=Stav.choices, default=Stav.NEPOSOUZENO, db_index=True)
    popis = models.TextField("popis zavedení / odůvodnění", blank=True,
                             help_text="Zavedeno: jak (nástroj, nastavení, dokument). Nezavedeno: proč to není přiměřené.")
    termin = models.DateField("termín", null=True, blank=True)
    priorita = models.PositiveSmallIntegerField(choices=PRIORITY, default=2)
    odpovedna = models.ForeignKey(Osoba, on_delete=models.SET_NULL, null=True, blank=True, related_name="opatreni",
                                  verbose_name="odpovědná osoba")
    overeno = models.DateField("naposledy ověřeno", null=True, blank=True)
    upomenuto = models.DateField(null=True, blank=True)
    zmeneno = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "bezpečnostní opatření"
        verbose_name_plural = "bezpečnostní opatření"
        ordering = ["poradi"]
        constraints = [models.UniqueConstraint(fields=["firma", "kod"], name="uniq_kyber_opatreni")]

    def __str__(self):
        return f"{self.kod} {self.text[:60]}"

    @property
    def nazev_oblasti(self):
        from .katalog import OBLASTI
        return OBLASTI.get(self.oblast, "")

    @property
    def problem(self):
        """Krátký text, co je s řádkem špatně (pro přehled), nebo ''."""
        if self.stav == self.Stav.NEZAVEDENO and self.povinne:
            return "Povinné minimum – nelze nezavést."
        if self.stav == self.Stav.NEZAVEDENO and not self.popis.strip():
            return "Chybí odůvodnění."
        if self.stav == self.Stav.PLAN and not (self.termin and self.odpovedna_id):
            return "Chybí termín nebo odpovědná osoba."
        if self.stav == self.Stav.ZAVEDENO and not self.popis.strip():
            return "Chybí popis zavedení."
        if self.stav == self.Stav.PLAN and self.termin and self.termin < timezone.localdate():
            return "Po termínu."
        return ""


class Ukol(FiremniModel):
    class Stav(models.TextChoices):
        OTEVRENY = "otevreny", "Otevřený"
        KONTROLA = "kontrola", "Ke kontrole"
        SPLNENO = "splneno", "Splněno"
        ZRUSENO = "zruseno", "Zrušeno"

    nazev = models.CharField("úkol", max_length=200)
    popis = models.TextField(blank=True)
    termin = models.DateField("termín", null=True, blank=True)
    stav = models.CharField(max_length=10, choices=Stav.choices, default=Stav.OTEVRENY, db_index=True)
    odpovedna = models.ForeignKey(Osoba, on_delete=models.SET_NULL, null=True, blank=True, related_name="ukoly",
                                  verbose_name="odpovědná osoba")
    zdroj = models.CharField(max_length=40, blank=True, help_text="např. § 11 ZKB, registrace, incident")
    opakovat_mesicu = models.PositiveSmallIntegerField("opakovat po (měsících)", null=True, blank=True,
                                                       help_text="Po splnění se založí další s posunutým termínem.")
    splneno = models.DateField(null=True, blank=True)
    upomenuto = models.DateField(null=True, blank=True)
    vytvoreno = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "úkol"
        verbose_name_plural = "úkoly"
        ordering = ["termin", "pk"]

    def __str__(self):
        return self.nazev

    @property
    def otevreny(self):
        return self.stav in (self.Stav.OTEVRENY, self.Stav.KONTROLA)


class Riziko(FiremniModel):
    class Stav(models.TextChoices):
        IDENTIFIKOVANO = "identifikovano", "Identifikováno"
        RESI_SE = "resi_se", "Řeší se"
        OSETRENO = "osetreno", "Ošetřeno"
        AKCEPTOVANO = "akceptovano", "Akceptováno"

    nazev = models.CharField("riziko", max_length=200)
    aktivum = models.CharField("aktivum", max_length=200, blank=True)
    hrozba = models.CharField("hrozba", max_length=200, blank=True)
    zranitelnost = models.CharField("zranitelnost", max_length=200, blank=True)
    dopad = models.PositiveSmallIntegerField(choices=STUPNE, default=2)
    pravdepodobnost = models.PositiveSmallIntegerField("pravděpodobnost", choices=STUPNE, default=2)
    navrh = models.TextField("návrh opatření", blank=True)
    opatreni = models.ManyToManyField(Opatreni, blank=True, related_name="rizika",
                                      verbose_name="související opatření z přehledu")
    stav = models.CharField(max_length=15, choices=Stav.choices, default=Stav.IDENTIFIKOVANO, db_index=True)
    vlastnik = models.ForeignKey(Osoba, on_delete=models.SET_NULL, null=True, blank=True, related_name="rizika",
                                 verbose_name="vlastník rizika")
    termin = models.DateField("termín ošetření / revize", null=True, blank=True)
    zduvodneni = models.TextField("zdůvodnění akceptace", blank=True)
    upomenuto = models.DateField(null=True, blank=True)
    zmeneno = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "riziko"
        verbose_name_plural = "rizika"
        ordering = ["stav", "-pk"]

    def __str__(self):
        return self.nazev

    @property
    def uroven(self):
        return self.dopad * self.pravdepodobnost

    @property
    def uroven_text(self):
        u = self.uroven
        return "kritické" if u >= 12 else "vysoké" if u >= 8 else "střední" if u >= 4 else "nízké"


class Incident(FiremniModel):
    """Kybernetická bezpečnostní událost / incident. Lhůty hlášení podle § 16 ZKB."""

    class Stav(models.TextChoices):
        UDALOST = "udalost", "Událost – posuzuje se"
        INCIDENT = "incident", "Incident – řeší se"
        VYRESENO = "vyreseno", "Vyřešeno"
        UZAVRENO = "uzavreno", "Uzavřeno"

    class Zaver(models.TextChoices):
        AUTO = "auto", "Podle výpočtu"
        ANO = "ano", "Významný – hlásit"
        NE = "ne", "Nevýznamný"

    OBLASTI = [
        ("o_provoz", "Provozní dopad na službu"),
        ("o_uzivatele", "Počet a typ zasažených uživatelů"),
        ("o_zdroje", "Zdroje potřebné k obnově"),
        ("o_aktiva", "Typ a umístění dotčených aktiv"),
        ("o_data", "Citlivost dotčených informací"),
        ("o_pricina", "Přímá příčina"),
    ]

    nazev = models.CharField("název", max_length=200)
    popis = models.TextField("popis", blank=True)
    zjisteno = models.DateTimeField("zjištěno", default=timezone.now)
    vyhodnoceno = models.DateTimeField("vyhodnoceno jako incident", null=True, blank=True,
                                       help_text="Od tohoto okamžiku běží lhůta 24 h pro prvotní hlášení.")
    vyreseno = models.DateTimeField("vyřešeno", null=True, blank=True)
    stav = models.CharField(max_length=10, choices=Stav.choices, default=Stav.UDALOST, db_index=True)
    ujma_prekrocena = models.BooleanField("překročena únosná míra újmy", default=False)
    o_provoz = models.PositiveSmallIntegerField("provozní dopad", choices=STUPNE, default=1)
    o_uzivatele = models.PositiveSmallIntegerField("zasažení uživatelé", choices=STUPNE, default=1)
    o_zdroje = models.PositiveSmallIntegerField("zdroje k obnově", choices=STUPNE, default=1)
    o_aktiva = models.PositiveSmallIntegerField("dotčená aktiva", choices=STUPNE, default=1)
    o_data = models.PositiveSmallIntegerField("citlivost dat", choices=STUPNE, default=1)
    o_pricina = models.PositiveSmallIntegerField("příčina", choices=STUPNE, default=1)
    zaver = models.CharField("závěr o významnosti", max_length=4, choices=Zaver.choices, default=Zaver.AUTO)
    umysl_vyloucen = models.BooleanField("úmyslné zavinění lze vyloučit", default=False)
    prvotni_hlaseni = models.DateTimeField("prvotní hlášení odesláno", null=True, blank=True)
    oznameni = models.DateTimeField("oznámení odesláno", null=True, blank=True)
    zaverecna_zprava = models.DateTimeField("závěrečná zpráva odeslána", null=True, blank=True)
    cislo_nukib = models.CharField("číslo hlášení v Portálu", max_length=60, blank=True)
    pricina = models.TextField("příčina a přijatá opatření", blank=True)
    resitel = models.ForeignKey(Osoba, on_delete=models.SET_NULL, null=True, blank=True, related_name="incidenty",
                                verbose_name="řeší")
    zalozil = models.ForeignKey("core.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    zmeneno = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "událost / incident"
        verbose_name_plural = "události a incidenty"
        ordering = ["-zjisteno"]

    def __str__(self):
        return self.nazev

    @property
    def hodnoty_oblasti(self):
        return [(n, getattr(self, k)) for k, n in self.OBLASTI]

    @property
    def vypocet_vyznamny(self):
        """Pravidlo z materiálu NÚKIB „Stanovení významnosti incidentu v nižším režimu“:
        překročena únosná újma A (některá oblast = 4 NEBO aspoň tři oblasti ≥ 3)."""
        h = [v for _, v in self.hodnoty_oblasti]
        return self.ujma_prekrocena and (max(h) >= 4 or sum(1 for v in h if v >= 3) >= 3)

    @property
    def vyznamny(self):
        if self.zaver == self.Zaver.ANO:
            return True
        if self.zaver == self.Zaver.NE:
            return False
        return self.vypocet_vyznamny

    @property
    def lhuty(self):
        """[(krok, do kdy, splněno kdy)] – jen u významného incidentu."""
        if not (self.vyznamny and self.vyhodnoceno):
            return []
        v = self.vyhodnoceno
        kroky = [("Prvotní hlášení", v + timedelta(hours=24), self.prvotni_hlaseni),
                 ("Oznámení incidentu", v + timedelta(hours=72), self.oznameni)]
        kroky.append(("Závěrečná zpráva", self.vyreseno + timedelta(days=30) if self.vyreseno else None,
                      self.zaverecna_zprava))
        return kroky

    @property
    def nejblizsi_lhuta(self):
        for krok, do, hotovo in self.lhuty:
            if do and not hotovo:
                return krok, do
        return None


class Skoleni(FiremniModel):
    class Typ(models.TextChoices):
        VSTUPNI = "vstupni", "Vstupní (uživatelé)"
        PRAVIDELNE = "pravidelne", "Pravidelné (uživatelé)"
        VEDENI = "vedeni", "Vrcholné vedení"
        ADMIN = "admin", "Administrátoři / pověřená osoba"

    datum = models.DateField("datum")
    typ = models.CharField(max_length=10, choices=Typ.choices)
    tema = models.CharField("téma", max_length=200)
    lektor = models.CharField("lektor / forma", max_length=200, blank=True)
    ucastnici = models.ManyToManyField(Osoba, blank=True, related_name="skoleni", verbose_name="účastníci")
    pristi = models.DateField("příští školení", null=True, blank=True)
    poznamka = models.TextField("poznámka", blank=True)
    upomenuto = models.DateField(null=True, blank=True)

    class Meta:
        verbose_name = "školení"
        verbose_name_plural = "školení"
        ordering = ["-datum"]

    def __str__(self):
        return f"{self.datum:%d.%m.%Y} {self.tema}"


class Dodavatel(FiremniModel):
    nazev = models.CharField("dodavatel", max_length=200)
    ico = models.CharField("IČO", max_length=12, blank=True)
    predmet = models.CharField("předmět plnění", max_length=200, blank=True,
                               help_text="Konektivita, správa serverů, hosting, servis…")
    vyznamny = models.BooleanField("významný pro bezpečnost služby", default=False)
    smlouva_ok = models.BooleanField("smlouva obsahuje náležitosti přílohy č. 2", default=False)
    smlouva = models.TextField("smlouva – poznámka", blank=True)
    kontakt = models.CharField("kontakt pro incidenty", max_length=200, blank=True)
    vzdaleny_pristup = models.BooleanField("má vzdálený přístup", default=False)
    revize = models.DateField("příští revize", null=True, blank=True)
    poznamka = models.TextField("poznámka", blank=True)
    upomenuto = models.DateField(null=True, blank=True)

    class Meta:
        verbose_name = "dodavatel"
        verbose_name_plural = "dodavatelé"
        ordering = ["-vyznamny", "nazev"]

    def __str__(self):
        return self.nazev


class PrehledVerze(FiremniModel):
    """Uzavřená verze přehledu opatření – § 3 odst. 2: aktualizace ≥ 1× ročně, uchovat ≥ 4 roky."""
    vytvoreno = models.DateTimeField(auto_now_add=True)
    vytvoril = models.ForeignKey("core.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    ucinnost = models.TextField("vyhodnocení účinnosti", blank=True)
    seznameno_vedeni = models.DateField("vedení seznámeno dne", null=True, blank=True)
    data = models.JSONField(default=list)

    class Meta:
        verbose_name = "verze přehledu opatření"
        verbose_name_plural = "verze přehledu opatření"
        ordering = ["-vytvoreno"]

    def __str__(self):
        return f"Přehled opatření {self.vytvoreno:%d.%m.%Y}"


class Nastaveni(FiremniModel):
    upominky = models.BooleanField("posílat upomínky e-mailem", default=True)
    kopie = models.CharField("kopie upomínek na", max_length=300, blank=True,
                             help_text="E-maily oddělené čárkou. Dostávají i týdenní souhrn (pondělí).")
    unosna_ujma = models.TextField(
        "únosná míra újmy", blank=True,
        help_text="§ 14 odst. 1 písm. a) – např. výpadek služby nad 4 h, nad 10 % zákazníků, škoda nad 100 000 Kč, "
                  "ohrožení smluvních nebo zákonných povinností.")

    class Meta:
        verbose_name = "nastavení kyberbezpečnosti"
        verbose_name_plural = "nastavení kyberbezpečnosti"
        constraints = [models.UniqueConstraint(fields=["firma"], name="uniq_kyber_nastaveni")]

    @classmethod
    def pro(cls, firma):
        return cls.objects.get_or_create(firma=firma)[0]

    @property
    def kopie_seznam(self):
        return [e.strip() for e in self.kopie.replace(";", ",").split(",") if e.strip()]
