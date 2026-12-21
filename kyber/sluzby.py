"""Operace modulu Kyberbezpečnost: katalog, nahrání dokumentů NÚKIB, úkoly z registrace, verze přehledu."""
import hashlib
from collections import Counter
from datetime import date

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from . import katalog, nukib
from .models import Dokument, Opatreni, PrehledVerze, Registrace, Riziko, Ukol, pridat_roky


def zaloz_katalog(firma, termin=None) -> int:
    """Doplní chybějící řádky přehledu z katalogu vyhlášky (existující nemění). Vrací počet nových."""
    existujici = set(Opatreni.objects.filter(firma=firma).values_list("kod", flat=True))
    nove = []
    for i, (kod, oblast, text, povinne, priorita, typ) in enumerate(katalog.POLOZKY):
        if kod in existujici:
            continue
        nove.append(Opatreni(firma=firma, kod=kod, oblast=oblast, text=text, povinne=povinne,
                             priorita=priorita, typ=typ, poradi=i, termin=termin))
    Opatreni.objects.bulk_create(nove)
    return len(nove)


def statistika(firma) -> dict:
    qs = Opatreni.objects.filter(firma=firma)
    pocty = Counter(qs.values_list("stav", flat=True))
    celkem = sum(pocty.values())
    hotovo = pocty.get(Opatreni.Stav.ZAVEDENO, 0) + pocty.get(Opatreni.Stav.NEZAVEDENO, 0)
    problemy = [o for o in qs.select_related("odpovedna") if o.problem]
    return {"celkem": celkem, "pocty": pocty, "hotovo": hotovo,
            "procent": round(100 * hotovo / celkem) if celkem else 0,
            "zavedeno": pocty.get(Opatreni.Stav.ZAVEDENO, 0),
            "plan": pocty.get(Opatreni.Stav.PLAN, 0),
            "neposouzeno": pocty.get(Opatreni.Stav.NEPOSOUZENO, 0),
            "nezavedeno": pocty.get(Opatreni.Stav.NEZAVEDENO, 0),
            "problemy": problemy}


class ChybaDokumentu(Exception):
    pass


@transaction.atomic
def nahraj_dokument(firma, uzivatel, nazev: str, data: bytes, druh: str = "", hlasky=None) -> Dokument:
    """
    Uloží dokument. PDF od NÚKIB se rozpozná a vytěží: z rozhodnutí vznikne/aktualizuje registrace,
    lhůty a úkoly; osvědčení se připojí k registraci (stejná spisová značka).
    hlasky: list, do kterého se přidají (úroveň, text) pro uživatele.
    """
    hlasky = hlasky if hlasky is not None else []
    sha = hashlib.sha256(data).hexdigest()
    if Dokument.objects.filter(firma=firma, sha256=sha).exists():
        raise ChybaDokumentu(f"Soubor {nazev} už je nahraný.")
    v = nukib.vytez(data) if data[:5] == b"%PDF-" else {}
    d = Dokument(firma=firma, nahral=uzivatel, sha256=sha, nazev=nazev)
    if v:
        d.druh = v["druh"]
        d.datum = v.get("datum")
        d.vytezeno = nukib.json_safe(v)
        d.nazev = ("Rozhodnutí o registraci " if v["druh"] == nukib.ROZHODNUTI else "Osvědčení – ") + \
            (v.get("cj") or nazev)
        if v.get("ico") and firma.ico and v["ico"] != firma.ico.replace(" ", ""):
            hlasky.append(("warning", f"Dokument je vydán na IČO {v['ico']} ({v.get('nazev')}), "
                                      f"ale firma {firma.nazev} má IČO {firma.ico}. Zkontrolujte, že jste ve správné firmě."))
    else:
        d.druh = druh or Dokument.Druh.JINE
    d.soubor.save(nazev, ContentFile(data), save=False)
    d.save()

    if v.get("druh") == nukib.ROZHODNUTI:
        reg, nova = _registrace_z_rozhodnuti(firma, v)
        d.registrace = reg
        d.save(update_fields=["registrace"])
        hlasky.append(("success", f"Vytěženo rozhodnutí {v.get('cj')}: {v.get('nazev')}, "
                                  f"služby: {'; '.join(v.get('sluzby') or []) or '—'}."))
        if not reg.datum_doruceni:
            hlasky.append(("warning", "Doplňte datum doručení rozhodnutí (datová schránka) – od něj běží lhůty."))
        Dokument.objects.filter(firma=firma, registrace__isnull=True,
                                vytezeno__spisova_znacka=reg.spisova_znacka).update(registrace=reg)
    elif v.get("druh") == nukib.OSVEDCENI:
        reg = Registrace.objects.filter(firma=firma, spisova_znacka=v.get("spisova_znacka")).first()
        if reg:
            d.registrace = reg
            d.save(update_fields=["registrace"])
            if not reg.datum_ohlaseni and v.get("datum_ukonu"):
                reg.datum_ohlaseni, reg.cj_ohlaseni = v["datum_ukonu"], v.get("cj", "")
                reg.save(update_fields=["datum_ohlaseni", "cj_ohlaseni", "zmeneno"])
        hlasky.append(("success", f"Osvědčení o úkonu „{v.get('ukon')}“ ze dne "
                                  f"{v['datum_ukonu']:%d. %m. %Y}" if v.get("datum_ukonu") else "Osvědčení uloženo."))
    return d


def _registrace_z_rozhodnuti(firma, v):
    reg = Registrace.objects.filter(firma=firma, spisova_znacka=v.get("spisova_znacka")).first() \
        or Registrace.objects.filter(firma=firma).first()
    nova = reg is None
    reg = reg or Registrace(firma=firma)
    reg.nazev = v.get("nazev") or reg.nazev
    reg.ico = v.get("ico") or reg.ico
    reg.sidlo = v.get("sidlo") or reg.sidlo
    reg.sluzby = "\n".join(v.get("sluzby") or []) or reg.sluzby
    reg.spisova_znacka = v.get("spisova_znacka") or reg.spisova_znacka
    reg.cj_rozhodnuti = v.get("cj") or reg.cj_rozhodnuti
    reg.datum_rozhodnuti = v.get("datum") or reg.datum_rozhodnuti
    reg.datum_ohlaseni = v.get("datum_ohlaseni") or reg.datum_ohlaseni
    reg.cj_ohlaseni = v.get("cj_ohlaseni") or reg.cj_ohlaseni
    if v.get("rezim_z_textu"):
        reg.rezim = v["rezim_z_textu"]
    reg.save()
    return reg, nova


def ukoly_z_registrace(reg: Registrace) -> int:
    """Založí (jednou) úkoly a termíny odvozené z doručení rozhodnutí. Vrací počet nových."""
    if not reg.datum_doruceni:
        return 0
    firma, dnes = reg.firma, timezone.localdate()
    lhuty = {p: d for p, d, _ in reg.lhuty}
    plan = [
        ("§ 11 ZKB", "Nahlásit kontaktní a doplňující údaje (§ 11 ZKB)",
         "Kontaktní a doplňující údaje k regulované službě přes Portál NÚKIB – pokud nebyly všechny uvedeny "
         "už v ohlášení. Ověřte v Portálu a označte jako splněné.",
         lhuty["Nahlásit kontaktní a doplňující údaje"], Ukol.Stav.KONTROLA, None),
        ("§ 13 ZKB", "Zavést bezpečnostní opatření (§ 13 ZKB, vyhl. 410/2025)",
         "Všechna opatření v přehledu posouzena: zavedeno / bude zavedeno s termínem / nezavedeno s odůvodněním. "
         "Povinné minimum (§ 3 odst. 2–6, § 4–6, § 10) zavedeno.",
         reg.termin_opatreni, Ukol.Stav.OTEVRENY, None),
        ("§ 15 ZKB", "Připravit hlášení incidentů (§ 15 ZKB)",
         "Metodika posuzování a únosná míra újmy (§ 10 písm. b, § 14 vyhlášky), přístup do Portálu NÚKIB, "
         "kdo hlásí a jak (náhradní kanál e-mail / datová schránka).",
         reg.termin_opatreni, Ukol.Stav.OTEVRENY, None),
        ("§ 3 odst. 2 vyhl.", "Roční aktualizace přehledu opatření a vyhodnocení účinnosti",
         "Uzavřít verzi přehledu v aplikaci, seznámit vedení (§ 4 písm. d), archivovat (min. 4 roky).",
         reg.termin_opatreni, Ukol.Stav.OTEVRENY, 12),
    ]
    nove = 0
    for zdroj, nazev, popis, termin, stav, opak in plan:
        if Ukol.objects.filter(firma=firma, zdroj=zdroj, nazev=nazev).exists():
            continue
        if zdroj == "§ 11 ZKB" and termin and termin < dnes:
            popis = "Lhůta uplynula " + f"{termin:%d. %m. %Y}. " + popis
        Ukol.objects.create(firma=firma, zdroj=zdroj, nazev=nazev, popis=popis, termin=termin, stav=stav,
                            opakovat_mesicu=opak)
        nove += 1
    # plánovaná opatření bez termínu dostanou konec zákonné lhůty
    Opatreni.objects.filter(firma=firma, termin__isnull=True).exclude(
        stav=Opatreni.Stav.ZAVEDENO).update(termin=reg.termin_opatreni)
    return nove


def splnit_ukol(u: Ukol):
    u.stav, u.splneno = Ukol.Stav.SPLNENO, timezone.localdate()
    u.save(update_fields=["stav", "splneno"])
    if u.opakovat_mesicu and u.termin:
        m = u.termin.month - 1 + u.opakovat_mesicu
        rok, mesic = u.termin.year + m // 12, m % 12 + 1
        den = min(u.termin.day, 28)
        Ukol.objects.create(firma=u.firma, nazev=u.nazev, popis=u.popis, zdroj=u.zdroj,
                            termin=date(rok, mesic, den), odpovedna=u.odpovedna,
                            opakovat_mesicu=u.opakovat_mesicu)


def uzavri_verzi(firma, uzivatel, ucinnost="", seznameno_vedeni=None) -> PrehledVerze:
    data = [{
        "kod": o.kod, "oblast": o.oblast, "text": o.text, "povinne": o.povinne, "stav": o.stav,
        "stav_text": o.get_stav_display(), "popis": o.popis, "priorita": o.priorita,
        "termin": o.termin.isoformat() if o.termin else None,
        "odpovedna": o.odpovedna.jmeno if o.odpovedna_id else "",
    } for o in Opatreni.objects.filter(firma=firma).select_related("odpovedna")]
    v = PrehledVerze.objects.create(firma=firma, vytvoril=uzivatel, ucinnost=ucinnost,
                                    seznameno_vedeni=seznameno_vedeni, data=data)
    Opatreni.objects.filter(firma=firma, stav=Opatreni.Stav.ZAVEDENO).update(overeno=timezone.localdate())
    return v


def vzorova_rizika(firma) -> int:
    opatreni = {o.kod: o for o in Opatreni.objects.filter(firma=firma)}
    nove = 0
    for nazev, aktivum, hrozba, zran, dopad, pst, navrh, kody in katalog.VZOROVA_RIZIKA_ISP:
        if Riziko.objects.filter(firma=firma, nazev=nazev).exists():
            continue
        r = Riziko.objects.create(firma=firma, nazev=nazev, aktivum=aktivum, hrozba=hrozba, zranitelnost=zran,
                                  dopad=dopad, pravdepodobnost=pst, navrh=navrh)
        r.opatreni.set([opatreni[k] for k in kody if k in opatreni])
        nove += 1
    return nove


def zbyva_dni(d):
    return (d - timezone.localdate()).days if d else None


__all__ = ["zaloz_katalog", "statistika", "nahraj_dokument", "ukoly_z_registrace", "splnit_ukol",
           "uzavri_verzi", "vzorova_rizika", "ChybaDokumentu", "pridat_roky"]
