from django.core.management.base import BaseCommand, CommandError

from ingest.doklady import vytez_cekajici, vytez_zpravu
from ingest.models import PrijataZprava


class Command(BaseCommand):
    help = "Vytěží přijaté zprávy. Bez parametrů všechny čekající, --zprava N jednu, --znovu přepíše neschválené."

    def add_arguments(self, parser):
        parser.add_argument("--zprava", type=int)
        parser.add_argument("--znovu", action="store_true")

    def handle(self, *args, zprava=None, znovu=False, **o):
        if zprava:
            try:
                z = PrijataZprava.objects.get(pk=zprava)
            except PrijataZprava.DoesNotExist:
                raise CommandError("Zpráva neexistuje.")
            for d in vytez_zpravu(z, znovu=znovu):
                self.stdout.write(f"{d.zdroj:14} {d} k úhradě {d.k_uhrade} – chyb {d.pocet_chyb}")
        else:
            self.stdout.write(f"vytěženo zpráv: {vytez_cekajici(limit=1000)}")
