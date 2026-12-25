"""
Vypíše, jak je v ABŘE zaúčtovaná přijatá faktura – vzor pro automatický zápis (cizí měna, přenesená daň).

  office-manage flexi_vzor --cizi            # posledních 10 přijatých faktur v cizí měně
  office-manage flexi_vzor PF0123/2026       # detail jedné faktury včetně položek (jen neprázdná pole)
  office-manage flexi_vzor --vydane          # posledních 10 VYDANÝCH faktur
  office-manage flexi_vzor --vydane FV0123/2026   # detail vydané faktury
  office-manage flexi_vzor --typy            # typy vydaných faktur (řada, zaúčtování)
"""
import json
from urllib.parse import quote

from django.core.management.base import BaseCommand, CommandError

from core.models import Firma
from flexi.client import FlexiClient, FlexiError

ZAJIMAVE = ("kod", "typDokl", "firma", "nazFirmy", "dic", "stat", "statDph", "mena", "kurz", "kurzMnozstvi",
            "datVyst", "duzpPuv", "duzpUcto", "datUcto", "datSplat", "cisDosle", "varSym", "popis",
            "sumZklZakl", "sumDphZakl", "sumOsv", "sumCelkem", "sumZklZaklMen", "sumDphZaklMen", "sumOsvMen",
            "sumCelkemMen", "typUcOp", "clenDph", "clenKonVykDph", "rezimDphK", "zdanitelneK", "primUcet",
            "protiUcet", "formaUhradyCis", "bezPolozek", "szbDphZakl", "uzpTuzemsko",
            "stredisko", "zakazka", "cisObj", "konSym", "formaUhrK", "bankovniUcet", "buc", "smerKod", "iban",
            "zaokrNaSumK", "zaokrJakSumK", "zaokrNaDphK", "zaokrJakDphK", "uvodTxt", "zavTxt", "stavUhrK")


def _cisty(z: dict) -> dict:
    return {k: v for k, v in z.items() if v not in (None, "", "0", "0.0", "0.00", [], {}, "false")}


class Command(BaseCommand):
    help = "Vzor zaúčtování přijaté faktury z ABRA Flexi (pro cizí měnu a přenesenou daň)."

    def add_arguments(self, p):
        p.add_argument("kod", nargs="?")
        p.add_argument("--cizi", action="store_true", help="vypsat posledních 10 faktur v cizí měně")
        p.add_argument("--vydane", action="store_true", help="evidence faktura-vydana místo přijatých")
        p.add_argument("--typy", action="store_true", help="vypsat typy vydaných faktur")
        p.add_argument("--firma", help="kód firmy ve Flexi (jinak první s nastaveným kódem)")

    def handle(self, *a, kod=None, cizi=False, firma=None, vydane=False, typy=False, **o):
        f = Firma.objects.filter(flexi_kod=firma).first() if firma else \
            Firma.objects.exclude(flexi_kod="").filter(aktivni=True).first()
        if not f:
            raise CommandError("Žádná firma s kódem Flexi.")
        c = FlexiClient(f.flexi_kod)
        ev = "faktura-vydana" if vydane else "faktura-prijata"
        try:
            if typy:
                for z in c.evidence("typ-faktury-vydane", detail="full", limit=50):
                    self.stdout.write(json.dumps(_cisty({k: z.get(k) for k in (
                        "kod", "nazev", "rada", "typUcOp", "clenDph", "stredisko", "mena", "splatDny",
                        "formaUhradyCis", "bankovniUcet", "typDoklK", "zaokrNaSumK", "zaokrJakSumK",
                        "zaokrNaDphK", "zaokrJakDphK", "formaUhrK")}), ensure_ascii=False))
                return
            if vydane and not kod:
                for z in c.evidence("faktura-vydana", detail="custom:kod,nazFirmy,mena,sumCelkem,datVyst,typDokl,"
                                    "typUcOp,stavUhrK", limit=10, order="datVyst@D"):
                    self.stdout.write(f"{z.get('kod'):16} {z.get('datVyst','')[:10]}  {z.get('mena','')[5:]:4} "
                                      f"{z.get('sumCelkem',''):>10}  {z.get('typDokl','')[5:]:10} "
                                      f"{z.get('typUcOp','')[5:]:12} {z.get('nazFirmy','')}")
                return
            if cizi or not kod:
                r = c.evidence("faktura-prijata/(mena != 'code:CZK')",
                               detail="custom:kod,nazFirmy,mena,sumCelkemMen,datVyst,typDokl,cisDosle",
                               limit=10, order="datVyst@D")
                for z in r:
                    self.stdout.write(f"{z.get('kod'):16} {z.get('datVyst','')[:10]}  {z.get('mena','')[5:]:4} "
                                      f"{z.get('sumCelkemMen',''):>10}  {z.get('typDokl','')[5:]:10} "
                                      f"{z.get('nazFirmy','')}  ({z.get('cisDosle','')})")
                if not r:
                    self.stdout.write("Žádná přijatá faktura v cizí měně.")
                return
            r = c.evidence(f"{ev}/(" + quote(f"kod = {c.hodnota(kod)}", safe="") + ")", detail="full", relations="polozkyFaktury")
            if not r:
                raise CommandError(f"Faktura {kod} nenalezena.")
            z = r[0]
            hlava = {k: z[k] for k in ZAJIMAVE if k in z}
            self.stdout.write(json.dumps(_cisty(hlava), ensure_ascii=False, indent=1))
            for p in z.get("polozkyFaktury", []) or []:
                self.stdout.write("--- položka")
                self.stdout.write(json.dumps(_cisty({k: p.get(k) for k in (
                    "nazev", "mnozMj", "cenaMj", "typSzbDphK", "szbDph", "sumZkl", "sumDph", "sumZklMen",
                    "clenDph", "clenKonVykDph", "typUcOp", "zdrojProSkl", "cenik", "mj", "typPolozkyK",
                    "typCenyDphK", "stredisko", "zakazka", "kod")}),
                    ensure_ascii=False, indent=1))
        except FlexiError as e:
            raise CommandError(str(e))
