from django.core.management.base import BaseCommand, CommandError

from core.models import Firma
from flexi.client import FlexiClient, FlexiError
from ingest.models import TypDokladu


class Command(BaseCommand):
    help = "Načte typy přijatých faktur z ABRA Flexi do aplikace (pro všechny firmy s kódem Flexi)."

    def handle(self, *a, **o):
        for firma in Firma.objects.filter(aktivni=True).exclude(flexi_kod=""):
            try:
                typy = FlexiClient(firma.flexi_kod).evidence("typ-faktury-prijate", detail="custom:kod,nazev", limit=0)
            except FlexiError as e:
                raise CommandError(f"{firma}: {e}")
            for t in typy:
                kod = (t.get("kod") or "").removeprefix("code:")
                if kod:
                    TypDokladu.objects.update_or_create(firma=firma, kod=kod, defaults={"nazev": t.get("nazev", kod)[:100]})
            self.stdout.write(f"{firma}: {len(typy)} typů – výchozí nastavte v adminu (Typy přijatých faktur).")
