"""
Stahování faktur ze schránky office-ingest přes IMAPS.

Postup pro každou zprávu v INBOXu:
  1. stáhnout celou zprávu (BODY.PEEK – na serveru se neoznačí jako přečtená)
  2. v jedné DB transakci uložit originál .eml + použitelné přílohy (PDF/ISDOC/XML)
  3. teprve PO úspěšném uložení přesunout zprávu do složky Zpracovano
     (chyba → složka Chyba; nic se nemaže)

Idempotence: Message-ID je v DB unikátní. Když proces spadne mezi krokem 2 a 3,
další běh zprávu pozná jako už uloženou a jen ji přesune.
"""
import hashlib
import imaplib
import logging
import os
import uuid
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from django.utils.text import get_valid_filename

from core.models import Firma

from .models import PrijataZprava, Priloha

log = logging.getLogger(__name__)

PRIPONY = {
    ".pdf": Priloha.Typ.PDF,
    ".isdoc": Priloha.Typ.ISDOC,
    ".isdocx": Priloha.Typ.ISDOC,
    ".xml": Priloha.Typ.XML,
}


# --- parsování -----------------------------------------------------------------
def _adresy(msg, *hlavicky):
    hodnoty = []
    for h in hlavicky:
        hodnoty += [str(v) for v in msg.get_all(h, [])]
    return [a.lower() for _, a in getaddresses(hodnoty) if a]


def urci_firmu(msg):
    """Firma podle původního příjemce (Delivered-To / X-Original-To / To / Cc)."""
    mapa = {
        f.email_faktury.lower(): f
        for f in Firma.objects.filter(aktivni=True).exclude(email_faktury="")
    }
    for adresa in _adresy(msg, "Delivered-To", "X-Original-To", "To", "Cc"):
        if adresa in mapa:
            return mapa[adresa], adresa
    return None, ""


def _datum(msg):
    try:
        d = parsedate_to_datetime(str(msg["Date"]))
    except (TypeError, ValueError):
        return None
    if timezone.is_naive(d):
        d = timezone.make_aware(d, timezone.get_default_timezone())
    return d


def _typ_prilohy(part, nazev):
    ext = os.path.splitext(nazev.lower())[1]
    if ext in PRIPONY:
        return PRIPONY[ext], ext
    if part.get_content_type() == "application/pdf":
        return Priloha.Typ.PDF, ".pdf"
    return None, ""


def _prilohy(msg):
    """Všechny části s použitelným souborem – i ve vnořených/přeposlaných zprávách."""
    for part in msg.walk():
        if part.is_multipart():
            continue
        nazev = part.get_filename() or ""
        typ, ext = _typ_prilohy(part, nazev)
        if typ is None:
            continue
        data = part.get_payload(decode=True) or b""
        if not data:
            continue
        yield part, (nazev or f"priloha{ext}"), typ, data


def zpracuj_zpravu(raw: bytes):
    """Uloží zprávu a přílohy. Vrací (PrijataZprava, nova: bool)."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    message_id = (str(msg.get("Message-ID") or "")).strip()
    if not message_id:
        message_id = "sha256:" + hashlib.sha256(raw).hexdigest()

    existujici = PrijataZprava.objects.filter(message_id=message_id).first()
    if existujici:
        return existujici, False

    firma, prijemce = urci_firmu(msg)

    with transaction.atomic():
        z = PrijataZprava(
            firma=firma,
            message_id=message_id[:998],
            odesilatel=str(msg.get("From", ""))[:500],
            prijemce=prijemce,
            predmet=str(msg.get("Subject", ""))[:500],
            datum=_datum(msg),
        )
        z.eml.save(f"{uuid.uuid4().hex}.eml", ContentFile(raw), save=False)
        z.save()

        pocet = 0
        for part, nazev, typ, data in _prilohy(msg):
            if len(data) > settings.INGEST_MAX_PRILOHA:
                log.warning("Příloha %s (%d B) je větší než limit – přeskočena", nazev, len(data))
                continue
            sha = hashlib.sha256(data).hexdigest()
            p = Priloha(
                zprava=z,
                firma=firma,
                nazev=nazev[:255],
                content_type=part.get_content_type()[:100],
                typ=typ,
                velikost=len(data),
                sha256=sha,
                duplicita=Priloha.objects.filter(sha256=sha, firma=firma).exists(),
            )
            bezpecny = get_valid_filename(nazev)[:150] or "priloha"
            p.soubor.save(f"{uuid.uuid4().hex[:12]}_{bezpecny}", ContentFile(data), save=False)
            p.save()
            pocet += 1

        if firma is None:
            z.stav = PrijataZprava.Stav.NEZARAZENO
        elif pocet == 0:
            z.stav = PrijataZprava.Stav.BEZ_PRILOH
        z.save(update_fields=["stav"])

    log.info("Uložena zpráva %s (%s), příloh: %d", z.pk, firma or "nezařazeno", pocet)
    return z, True


# --- IMAP ------------------------------------------------------------------------
def _presun(m, uid, slozka, umi_move):
    if umi_move:
        m.uid("MOVE", uid, slozka)
    else:
        m.uid("COPY", uid, slozka)
        m.uid("STORE", uid, "+FLAGS", r"(\Deleted)")


def stahni(dry_run=False, limit=None):
    s = settings
    vysledek = {"nove": 0, "uz_ulozene": 0, "chyby": 0, "nahled": []}
    presouvat = s.INGEST_PRESOUVAT and not dry_run

    m = imaplib.IMAP4_SSL(s.INGEST_IMAP_HOST, s.INGEST_IMAP_PORT, timeout=60)
    try:
        m.login(s.INGEST_IMAP_USER, s.INGEST_IMAP_PASSWORD)
        _, caps = m.capability()
        umi_move = "MOVE" in caps[0].decode().upper().split()

        if presouvat:
            for slozka in (s.INGEST_SLOZKA_OK, s.INGEST_SLOZKA_CHYBA):
                m.create(slozka)  # když už existuje, server vrátí NO – nevadí
                m.subscribe(slozka)

        m.select("INBOX", readonly=not presouvat)
        _, data = m.uid("SEARCH", None, "ALL")
        uids = data[0].split()
        if limit:
            uids = uids[:limit]

        for uid in uids:
            _, data = m.uid("FETCH", uid, "(BODY.PEEK[])")
            raw = next((x[1] for x in data if isinstance(x, tuple)), None)
            if raw is None:
                continue

            if dry_run:
                msg = BytesParser(policy=policy.default).parsebytes(raw)
                firma, _ = urci_firmu(msg)
                nazvy = [n for _, n, _, _ in _prilohy(msg)]
                vysledek["nahled"].append((str(msg.get("Subject", "")), str(firma or "nezařazeno"), nazvy))
                continue

            try:
                _, nova = zpracuj_zpravu(raw)
                vysledek["nove" if nova else "uz_ulozene"] += 1
                cil = s.INGEST_SLOZKA_OK
            except Exception:
                log.exception("Chyba při zpracování zprávy UID %s", uid.decode())
                vysledek["chyby"] += 1
                cil = s.INGEST_SLOZKA_CHYBA

            if presouvat:
                _presun(m, uid, cil, umi_move)

        if presouvat and not umi_move:
            m.expunge()
    finally:
        try:
            m.logout()
        except Exception:
            pass

    return vysledek
