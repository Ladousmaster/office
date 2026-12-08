from django.core.management.base import BaseCommand, CommandError

from flexi.zapis import ZapisChyba, sestav, zapis_prijatou
from ingest.models import PrijatyDoklad


class Command(BaseCommand):
    help = "Zkušební zápis přijatého dokladu do Flexi v režimu dry-run (Flexi nic neuloží)."

    def add_arguments(self, parser):
        parser.add_argument("doklad", type=int)

    def handle(self, *a, doklad, **o):
        d = PrijatyDoklad.objects.select_related("firma", "typ_dokladu").get(pk=doklad)
        if d.typ_dokladu_id:
            self.stdout.write(str(sestav(d, f"in:{d.dodavatel_ico}")))
        try:
            self.stdout.write(self.style.SUCCESS(zapis_prijatou(d, dry_run=True)))
        except ZapisChyba as e:
            raise CommandError(str(e))
