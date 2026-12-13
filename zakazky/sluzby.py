"""Bilance zakázky: příjmy z vydaných faktur, náklady z přijatých dokladů (vše bez DPH)."""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.db.models import Sum

NULA = Decimal("0.00")


@dataclass
class Bilance:
    prijmy: Decimal = NULA            # vystavené faktury bez DPH (bez konceptů a storen)
    prijmy_uhrazeno: Decimal = NULA
    prijmy_koncepty: Decimal = NULA
    naklady: Decimal = NULA           # přijaté doklady bez DPH (bez záloh – ty se promítnou v konečné faktuře)
    zalohy: Decimal = NULA            # zaplacené zálohové faktury (informativně)
    pocet_vydanych: int = 0
    pocet_prijatych: int = 0
    rozpocet: Decimal | None = None
    rozpocet_naklady: Decimal | None = None

    @property
    def zisk(self):
        return self.prijmy - self.naklady

    @property
    def marze(self):
        return (self.zisk / self.prijmy * 100).quantize(Decimal("0.1")) if self.prijmy else None

    @property
    def zbyva_vyfakturovat(self):
        return (self.rozpocet - self.prijmy) if self.rozpocet is not None else None

    @property
    def cerpani_nakladu(self):
        if not self.rozpocet_naklady:
            return None
        return (self.naklady / self.rozpocet_naklady * 100).quantize(Decimal("0.1"))


def zaklad_dokladu(d) -> Decimal:
    return (d.zaklad_zakl or 0) + (d.zaklad_sniz or 0) + (d.zaklad_osv or 0)


def bilance(z) -> Bilance:
    from faktury.models import Faktura
    from ingest.models import PrijatyDoklad

    b = Bilance(rozpocet=z.rozpocet, rozpocet_naklady=z.rozpocet_naklady)
    vydane = Faktura.objects.filter(evid_zakazka=z)
    platne = vydane.exclude(stav__in=[Faktura.Stav.KONCEPT, Faktura.Stav.STORNO])
    b.prijmy = platne.aggregate(s=Sum("celkem_bez_dph"))["s"] or NULA
    b.prijmy_uhrazeno = platne.filter(stav=Faktura.Stav.UHRAZENA).aggregate(s=Sum("celkem_bez_dph"))["s"] or NULA
    b.prijmy_koncepty = vydane.filter(stav=Faktura.Stav.KONCEPT).aggregate(s=Sum("celkem_bez_dph"))["s"] or NULA
    b.pocet_vydanych = platne.count()
    for d in PrijatyDoklad.objects.filter(evid_zakazka=z).exclude(stav=PrijatyDoklad.Stav.ZAMITNUTO):
        if d.druh_isdoc in ("zalohFaktura", "zdd"):
            b.zalohy += d.k_uhrade or NULA if d.druh_isdoc == "zalohFaktura" else NULA
            continue
        b.naklady += zaklad_dokladu(d)
        b.pocet_prijatych += 1
    return b


def navrh_kodu(firma) -> str:
    from .models import Zakazka
    rok = date.today().year
    n = Zakazka.objects.filter(firma=firma, kod__startswith=f"{rok}-").count() + 1
    while Zakazka.objects.filter(firma=firma, kod=f"{rok}-{n:03d}").exists():
        n += 1
    return f"{rok}-{n:03d}"
