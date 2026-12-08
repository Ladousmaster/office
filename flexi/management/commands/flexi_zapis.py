from django.core.management.base import BaseCommand

from flexi.zapis import ZapisChyba, zapis_prijatou
from ingest.models import PrijatyDoklad


class Command(BaseCommand):
    help = "Zapíše do ABRA Flexi všechny schválené přijaté doklady (např. po zprovoznění spojení)."

    def handle(self, *a, **o):
        for d in PrijatyDoklad.objects.filter(stav=PrijatyDoklad.Stav.SCHVALENO).select_related("firma", "typ_dokladu"):
            try:
                self.stdout.write(self.style.SUCCESS(f"{d}: {zapis_prijatou(d)}"))
            except ZapisChyba as e:
                self.stdout.write(self.style.ERROR(f"{d}: {e}"))
