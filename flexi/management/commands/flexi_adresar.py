from django.core.management.base import BaseCommand

from core.models import Firma
from flexi.adresar import synchronizuj
from flexi.client import FlexiError


class Command(BaseCommand):
    help = "Načte adresář, bankovní účty (a zakázky) z ABRA Flexi (všechny firmy s kódem Flexi). Vhodné pro noční timer."

    def handle(self, *a, **o):
        chyba = False
        for firma in Firma.objects.filter(aktivni=True).exclude(flexi_kod=""):
            try:
                s = synchronizuj(firma)
                self.stdout.write(f"{firma}: adres {s['adres']}, účtů {s['uctu']}, odběratelé "
                                  f"+{s['odberatelu_novych']} / aktualizováno {s['odberatelu_aktualizovanych']}")
                for p in s["preskoceno"]:
                    self.stdout.write(f"  přeskočeno: {p}")
                if firma.ma_modul("zakazky"):
                    from zakazky.abra import synchronizuj as sync_zakazky
                    z = sync_zakazky(firma)
                    self.stdout.write(f"  zakázky: +{z['nove']} / aktualizováno {z['aktualizovane']}")
            except FlexiError as e:
                chyba = True
                self.stderr.write(f"{firma}: {e}")
        if chyba:
            raise SystemExit(1)
