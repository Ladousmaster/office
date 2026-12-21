"""
Registr modulů. Superuser přiděluje moduly firmám (core.FirmaModul); menu a přístup se řídí tímto seznamem.
Nový modul = nová Django app + záznam sem.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Modul:
    kod: str
    nazev: str
    znacka: str            # elektrotechnické značení v UI (-K1, -K2…)
    url: str | None        # název URL úvodní stránky modulu
    popis: str
    dostupny: bool = True  # False = připravujeme (v menu šedě)


MODULY: dict[str, Modul] = {m.kod: m for m in [
    Modul("ingest", "Přijaté faktury", "-K1", "ingest:seznam",
          "Příjem faktur e-mailem, vytěžení ISDOC/PDF, schvalování."),
    Modul("faktury", "Vydané faktury", "-K2", "faktury:seznam",
          "Vystavení faktur, PDF s QR Platbou, odeslání e-mailem, periodické faktury."),
    Modul("flexi", "ABRA Flexi", "-K3", None,
          "Napojení na ABRA Flexi – číslování, adresář, zápis dokladů.", dostupny=False),
    Modul("zakazky", "Zakázky", "-K4", "zakazky:seznam",
          "Evidence zakázek, přiřazení vydaných a přijatých faktur, bilance (příjmy, náklady, zisk)."),
    Modul("kyber", "Kyberbezpečnost", "-K5", "kyber:prehled",
          "NÚKIB / NIS2: registrace a lhůty, přehled opatření (vyhl. 410/2025), rizika, incidenty, školení, upomínky."),
]}

VOLBY = [(m.kod, f"{m.znacka} {m.nazev}") for m in MODULY.values()]
