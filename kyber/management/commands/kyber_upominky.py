from django.core.management.base import BaseCommand

from core.models import Firma
from kyber import upominky


class Command(BaseCommand):
    help = "Upomínky termínů modulu Kyberbezpečnost (spouštět denně)."

    def add_arguments(self, p):
        p.add_argument("--nasucho", action="store_true", help="jen vypsat, nic neposílat")

    def handle(self, *a, nasucho=False, **kw):
        for f in Firma.objects.filter(aktivni=True):
            if not f.ma_modul("kyber"):
                continue
            for r in upominky.spust(f, nasucho=nasucho):
                self.stdout.write(f"{f.nazev}: {r}")
