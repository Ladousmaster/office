"""Parser ISDOC (.isdoc XML / .isdocx ZIP) – pro jakéhokoli dodavatele. Převzato z ověřeného parser_isdoc.py."""

import json
import sys
import zipfile
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from xml.etree import ElementTree as ET

NS = {"i": "http://isdoc.cz/namespace/2013"}

TYP_DOKLADU = {
    "1": "faktura",
    "2": "opravný daňový doklad (dobropis)",
    "3": "opravný daňový doklad (vrubopis)",
    "4": "zálohová faktura (nedaňová)",
    "5": "daňový doklad k přijaté záloze",
    "6": "opravný daňový doklad k přijaté záloze (dobropis)",
    "7": "opravný daňový doklad k přijaté záloze (vrubopis)",
}


def nacti_xml(cesta: str) -> bytes:
    if cesta.lower().endswith(".isdocx"):
        with zipfile.ZipFile(cesta) as z:
            jmeno = next(n for n in z.namelist() if n.lower().endswith(".isdoc"))
            return z.read(jmeno)
    with open(cesta, "rb") as f:
        return f.read()


def _t(el, cesta, default=""):
    x = el.find(cesta, NS) if el is not None else None
    return (x.text or "").strip() if x is not None and x.text else default


def _d(el, cesta):
    s = _t(el, cesta)
    return Decimal(s) if s else None


@dataclass
class Strana:
    nazev: str = ""
    ico: str = ""
    dic: str = ""


@dataclass
class Polozka:
    radek: str
    artikl: str
    popis: str
    mnozstvi: Decimal | None
    mj: str
    cena_mj: Decimal | None
    zaklad: Decimal | None
    dph: Decimal | None
    sazba: Decimal | None
    dodaci_list: str = ""


@dataclass
class Vysledek:
    typ: str = ""
    cislo_faktury: str = ""
    uuid: str = ""
    poznamka: str = ""
    datum_vystaveni: str = ""
    duzp: str = ""
    datum_splatnosti: str = ""
    platce_dph: bool = True
    mena: str = "CZK"
    dodavatel: Strana = field(default_factory=Strana)
    odberatel: Strana = field(default_factory=Strana)
    objednavky: list = field(default_factory=list)   # [(číslo dodavatele, naše číslo objednávky)]
    polozky: list = field(default_factory=list)
    rozpis_dph: list = field(default_factory=list)
    zaklad_celkem: Decimal | None = None
    celkem_s_dph: Decimal | None = None
    zaplacene_zalohy: Decimal | None = None
    celkem_k_uhrade: Decimal | None = None
    cislo_uctu: str = ""
    iban: str = ""
    variabilni_symbol: str = ""
    konstantni_symbol: str = ""
    podepsano: bool = False
    kontroly: list = field(default_factory=list)


def _strana(party):
    return Strana(
        nazev=_t(party, "i:Party/i:PartyName/i:Name"),
        ico=_t(party, "i:Party/i:PartyIdentification/i:ID"),
        dic=_t(party, "i:Party/i:PartyTaxScheme/i:CompanyID"),
    )


def parsuj(xml: bytes) -> Vysledek:
    root = ET.fromstring(xml)
    v = Vysledek()
    v.typ = TYP_DOKLADU.get(_t(root, "i:DocumentType"), "neznámý typ " + _t(root, "i:DocumentType"))
    v.cislo_faktury = _t(root, "i:ID")
    v.uuid = _t(root, "i:UUID")
    v.poznamka = _t(root, "i:Note")
    v.datum_vystaveni = _t(root, "i:IssueDate")
    v.duzp = _t(root, "i:TaxPointDate")
    v.platce_dph = _t(root, "i:VATApplicable").lower() == "true"
    v.mena = _t(root, "i:ForeignCurrencyCode") or _t(root, "i:LocalCurrencyCode") or "CZK"
    v.dodavatel = _strana(root.find("i:AccountingSupplierParty", NS))
    v.odberatel = _strana(root.find("i:AccountingCustomerParty", NS))

    for o in root.findall("i:OrderReferences/i:OrderReference", NS):
        v.objednavky.append((_t(o, "i:SalesOrderID"), _t(o, "i:ExternalOrderID")))

    radky = root.findall("i:InvoiceLines/i:InvoiceLine", NS) or list(root.iter(f"{{{NS['i']}}}InvoiceLine"))
    for ln in radky:
        q = ln.find("i:InvoicedQuantity", NS)
        dl = ln.find("i:DeliveryNoteReference", NS)
        v.polozky.append(Polozka(
            radek=_t(ln, "i:ID"),
            artikl=_t(ln, "i:Item/i:SellersItemIdentification/i:ID"),
            popis=_t(ln, "i:Item/i:Description"),
            mnozstvi=Decimal(q.text) if q is not None and q.text else None,
            mj=q.get("unitCode", "") if q is not None else "",
            cena_mj=_d(ln, "i:UnitPrice"),
            zaklad=_d(ln, "i:LineExtensionAmount"),
            dph=_d(ln, "i:LineExtensionTaxAmount"),
            sazba=_d(ln, "i:ClassifiedTaxCategory/i:Percent"),
            dodaci_list=dl.get("ref", "") if dl is not None else "",
        ))

    for st in root.findall("i:TaxTotal/i:TaxSubTotal", NS):
        v.rozpis_dph.append({
            "sazba": _d(st, "i:TaxCategory/i:Percent"),
            "zaklad": _d(st, "i:TaxableAmount"),
            "dph": _d(st, "i:TaxAmount"),
        })

    v.zaklad_celkem = _d(root, "i:LegalMonetaryTotal/i:TaxExclusiveAmount")
    v.celkem_s_dph = _d(root, "i:LegalMonetaryTotal/i:TaxInclusiveAmount")
    v.zaplacene_zalohy = _d(root, "i:LegalMonetaryTotal/i:PaidDepositsAmount")
    v.celkem_k_uhrade = _d(root, "i:LegalMonetaryTotal/i:PayableAmount")

    det = root.find("i:PaymentMeans/i:Payment/i:Details", NS)
    if det is not None:
        v.datum_splatnosti = _t(det, "i:PaymentDueDate")
        ucet, banka = _t(det, "i:ID"), _t(det, "i:BankCode")
        v.cislo_uctu = f"{ucet}/{banka}" if ucet and banka else ucet
        v.iban = _t(det, "i:IBAN").replace(" ", "")
        v.variabilni_symbol = _t(det, "i:VariableSymbol")
        v.konstantni_symbol = _t(det, "i:ConstantSymbol")

    v.podepsano = root.find("{http://www.w3.org/2000/09/xmldsig#}Signature") is not None
    zkontroluj(v)
    return v


# --- kontroly ----------------------------------------------------------------------
def iban_platny(iban: str) -> bool:
    s = iban[4:] + iban[:4]
    return int("".join(str(int(c, 36)) for c in s)) % 97 == 1


def ucet_z_cz_ibanu(iban: str) -> str:
    """CZ65 0800 000019 2000145399 → 19-2000145399/0800"""
    banka, predcisli, cislo = iban[4:8], iban[8:14].lstrip("0"), iban[14:].lstrip("0")
    return f"{predcisli + '-' if predcisli else ''}{cislo}/{banka}"


def zkontroluj(v: Vysledek):
    k = v.kontroly

    def ok(nazev, a, b):
        k.append(("✔" if a == b else "✗") + f" {nazev}: {a} {'=' if a == b else '≠'} {b}")

    if v.polozky and v.zaklad_celkem is not None:
        ok("součet položek = základ celkem", sum(p.zaklad or 0 for p in v.polozky), v.zaklad_celkem)
    if v.rozpis_dph and v.celkem_s_dph is not None:
        ok("rozpis DPH = celkem s DPH", sum(x["zaklad"] + x["dph"] for x in v.rozpis_dph), v.celkem_s_dph)
    if v.celkem_s_dph is not None and v.celkem_k_uhrade is not None:
        if v.typ.startswith("daňový doklad k přijaté záloze"):
            # záloha už je zaplacená – doklad slouží jen k nároku na odpočet DPH
            k.append(("✔" if v.celkem_k_uhrade == 0 else "✗")
                     + f" doklad k záloze: k úhradě {v.celkem_k_uhrade} (má být 0, záloha už zaplacena)")
        else:
            ok("celkem s DPH − zálohy = k úhradě",
               v.celkem_s_dph - (v.zaplacene_zalohy or 0), v.celkem_k_uhrade)
    for x in v.rozpis_dph:
        if x["sazba"] is not None and x["zaklad"] is not None and x["dph"] is not None:
            spoctena = (x["zaklad"] * x["sazba"] / 100).quantize(Decimal("0.01"))
            if abs(spoctena - x["dph"]) > Decimal("0.05"):
                k.append(f"✗ DPH {x['sazba']} %: z {x['zaklad']} vychází {spoctena}, na dokladu {x['dph']}")
    if v.iban:
        k.append(("✔" if iban_platny(v.iban) else "✗") + f" IBAN kontrolní součet ({v.iban})")
        if v.iban.startswith("CZ") and v.cislo_uctu:
            ok("IBAN odpovídá číslu účtu", ucet_z_cz_ibanu(v.iban), v.cislo_uctu)
    if not v.datum_splatnosti and v.celkem_k_uhrade:
        k.append("✗ chybí datum splatnosti, přitom je co platit")
    if not v.polozky:
        k.append("✗ ISDOC neobsahuje žádné položky (InvoiceLine) – zkontrolujte proti PDF.")
