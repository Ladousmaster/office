from django.core.management.base import BaseCommand, CommandError

from core.models import Firma
from flexi.client import FlexiClient, FlexiError


class Command(BaseCommand):
    help = "Vypíše firmy z ABRA Flexi; s --import je založí v office (existující nemění)."

    def add_arguments(self, parser):
        parser.add_argument("--import", action="store_true", dest="importovat",
                            help="Založit chybějící firmy v databázi office.")

    def handle(self, *args, importovat=False, **opts):
        try:
            firmy = FlexiClient().seznam_firem()
        except FlexiError as e:
            raise CommandError(str(e))

        if not firmy:
            self.stdout.write(self.style.WARNING("Flexi nevrátilo žádnou firmu (práva API uživatele?)."))
            return

        for f in firmy:
            kod = f.get("dbNazev", "")
            nazev = f.get("nazev", "")
            radek = f"{kod:45} {nazev}"
            if importovat and kod:
                _, nova = Firma.objects.get_or_create(flexi_kod=kod, defaults={"nazev": nazev or kod})
                radek += "   [založena]" if nova else "   [už existuje]"
            self.stdout.write(radek)

        self.stdout.write(self.style.SUCCESS(f"Celkem {len(firmy)} firem."))
