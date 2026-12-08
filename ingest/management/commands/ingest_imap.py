from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from ingest.imap import stahni


class Command(BaseCommand):
    help = "Stáhne faktury ze schránky office-ingest (IMAP) do office."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true",
                            help="Jen vypíše, co by se stáhlo. Nic neukládá ani nepřesouvá.")
        parser.add_argument("--limit", type=int, default=None, help="Zpracovat nejvýš N zpráv.")

    def handle(self, *args, dry_run=False, limit=None, **opts):
        if not settings.INGEST_IMAP_USER or not settings.INGEST_IMAP_PASSWORD:
            raise CommandError("Chybí INGEST_IMAP_USER / INGEST_IMAP_PASSWORD v env.")

        v = stahni(dry_run=dry_run, limit=limit)

        if dry_run:
            for predmet, firma, prilohy in v["nahled"]:
                self.stdout.write(f"[{firma}] {predmet}  →  {', '.join(prilohy) or '(bez příloh)'}")
            self.stdout.write(self.style.SUCCESS(f"Zpráv v INBOXu: {len(v['nahled'])} (dry-run)"))
            return

        self.stdout.write(
            f"nové: {v['nove']}, už uložené: {v['uz_ulozene']}, chyby: {v['chyby']}"
        )
        # vytěžení nových zpráv – chyba vytěžení nesmí zastavit příjem
        from ingest.doklady import vytez_cekajici
        try:
            self.stdout.write(f"vytěženo zpráv: {vytez_cekajici()}")
        except Exception as e:
            self.stderr.write(f"vytěžení selhalo: {e}")
        if v["chyby"]:
            raise CommandError(f"{v['chyby']} zpráv skončilo ve složce {settings.INGEST_SLOZKA_CHYBA}.")
