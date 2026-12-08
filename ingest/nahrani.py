"""
Ruční nahrání faktury ze souboru (PDF / ISDOC). Vznikne stejná PrijataZprava jako z e-mailu,
takže zbytek (vytěžení, kontroly, zápis do ABRY) běží úplně stejně.
Originál se uloží jako .eml s nahranými soubory – archiv je jednotný.
"""
import hashlib
import os
import uuid
from email.message import EmailMessage
from email.utils import format_datetime

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from django.utils.text import get_valid_filename

from .models import Priloha, PrijataZprava

PRIPONY = {".pdf": Priloha.Typ.PDF, ".isdoc": Priloha.Typ.ISDOC, ".isdocx": Priloha.Typ.ISDOC, ".xml": Priloha.Typ.XML}
MIME = {Priloha.Typ.PDF: ("application", "pdf"), Priloha.Typ.ISDOC: ("application", "octet-stream"),
        Priloha.Typ.XML: ("application", "xml")}


class NahraniChyba(Exception):
    pass


def over_soubor(nazev: str, data: bytes) -> str:
    """Typ přílohy podle přípony A obsahu – nevěříme jen příponě."""
    ext = os.path.splitext(nazev.lower())[1]
    typ = PRIPONY.get(ext)
    if typ is None:
        raise NahraniChyba(f"{nazev}: podporované jsou jen PDF, ISDOC (.isdoc/.isdocx) a XML.")
    if not data:
        raise NahraniChyba(f"{nazev}: soubor je prázdný.")
    if len(data) > settings.INGEST_MAX_PRILOHA:
        raise NahraniChyba(f"{nazev}: soubor je větší než {settings.INGEST_MAX_PRILOHA // 1024 // 1024} MB.")
    if typ == Priloha.Typ.PDF and not data.startswith(b"%PDF-"):
        raise NahraniChyba(f"{nazev}: nevypadá jako PDF.")
    if ext == ".isdocx" and not data.startswith(b"PK"):
        raise NahraniChyba(f"{nazev}: nevypadá jako ISDOCX (ZIP).")
    if ext in (".isdoc", ".xml") and b"<" not in data[:200]:
        raise NahraniChyba(f"{nazev}: nevypadá jako XML.")
    return typ


def seskup(soubory: list[tuple[str, bytes]]) -> list[list[tuple[str, bytes]]]:
    """Každé PDF = jedna faktura; ISDOC se stejným názvem patří k němu, ostatní ISDOC/XML samostatně."""
    kmen = lambda n: os.path.splitext(n.lower())[0]
    pdfka = [s for s in soubory if s[0].lower().endswith(".pdf")]
    ostatni = [s for s in soubory if not s[0].lower().endswith(".pdf")]
    skupiny = [[p] for p in pdfka]
    for s in ostatni:
        cil = next((g for g in skupiny if kmen(g[0][0]) == kmen(s[0])), None)
        if cil:
            cil.append(s)
        elif len(pdfka) == 1 and len(ostatni) == 1:
            skupiny[0].append(s)       # jedno PDF + jeden ISDOC s jiným jménem = zjevně k sobě
        else:
            skupiny.append([s])
    return skupiny


@transaction.atomic
def uloz(firma, uzivatel, skupina: list[tuple[str, bytes]]) -> PrijataZprava:
    ted = timezone.now()
    kdo = uzivatel.get_full_name() or uzivatel.get_username()
    nazvy = ", ".join(n for n, _ in skupina)

    msg = EmailMessage()
    msg["From"] = f"Ruční nahrání ({kdo})"
    msg["Subject"] = nazvy[:200]
    msg["Date"] = format_datetime(ted)
    msg["Message-ID"] = f"<nahrani-{uuid.uuid4().hex}@office.rudolf.cz>"
    msg.set_content(f"Soubory nahrány ručně v office.rudolf.cz uživatelem {kdo}.")
    for nazev, data in skupina:
        hl, pod = MIME[over_soubor(nazev, data)]
        msg.add_attachment(data, maintype=hl, subtype=pod, filename=nazev)

    z = PrijataZprava(firma=firma, message_id=msg["Message-ID"], odesilatel=msg["From"][:500],
                      prijemce="ruční nahrání", predmet=nazvy[:500], datum=ted)
    z.eml.save(f"{uuid.uuid4().hex}.eml", ContentFile(msg.as_bytes()), save=False)
    z.save()
    for nazev, data in skupina:
        sha = hashlib.sha256(data).hexdigest()
        p = Priloha(zprava=z, firma=firma, nazev=nazev[:255], content_type="/".join(MIME[over_soubor(nazev, data)]),
                    typ=over_soubor(nazev, data), velikost=len(data), sha256=sha,
                    duplicita=Priloha.objects.filter(sha256=sha, firma=firma).exists())
        bezpecny = get_valid_filename(nazev)[:150] or "priloha"
        p.soubor.save(f"{uuid.uuid4().hex[:12]}_{bezpecny}", ContentFile(data), save=False)
        p.save()
    return z
