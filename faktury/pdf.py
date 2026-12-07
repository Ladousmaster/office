"""
PDF vydané faktury (ReportLab). Nezávislé na Djangu – vstupem je slovník z faktury.data_pro_pdf().

Obsah podle zákona o DPH / o účetnictví: dodavatel + odběratel (IČO, DIČ), číslo dokladu,
datum vystavení, DUZP (plátce), rozsah plnění, základ a DPH po sazbách, celkem.
"""
from io import BytesIO
from pathlib import Path

from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from .cesko import iban_formatovany, kc, mnozstvi, spd

FONTY = Path(__file__).resolve().parent.parent / "static" / "fonts"
MODRA = colors.HexColor("#162583")
ORANZOVA = colors.HexColor("#F08217")
INK = colors.HexColor("#1A1836")
SEDA = colors.HexColor("#5A5C70")
LINKA = colors.HexColor("#E2E3EA")
PODKLAD = colors.HexColor("#F3F4F7")

_registrovano = False


def _fonty():
    global _registrovano
    if not _registrovano:
        for n in ("Inter-Regular", "Inter-SemiBold", "Inter-Bold", "InterDisplay-Bold"):
            pdfmetrics.registerFont(TTFont(n, str(FONTY / f"{n}.ttf")))
        _registrovano = True


def _styly():
    z = dict(fontName="Inter-Regular", fontSize=9, leading=12.5, textColor=INK)
    return {
        "t": ParagraphStyle("t", **z),
        "mala": ParagraphStyle("mala", **{**z, "fontSize": 7.5, "leading": 10, "textColor": SEDA}),
        "stitek": ParagraphStyle("stitek", **{**z, "fontName": "Inter-SemiBold", "fontSize": 7,
                                              "leading": 9, "textColor": SEDA}),
        "tucne": ParagraphStyle("tucne", **{**z, "fontName": "Inter-SemiBold"}),
        "firma": ParagraphStyle("firma", **{**z, "fontName": "Inter-Bold", "fontSize": 11, "leading": 14}),
        "nadpis": ParagraphStyle("nadpis", **{**z, "fontName": "InterDisplay-Bold", "fontSize": 18,
                                              "leading": 21, "textColor": MODRA, "alignment": TA_RIGHT}),
        "cislo": ParagraphStyle("cislo", **{**z, "fontName": "Inter-SemiBold", "fontSize": 11,
                                            "leading": 14, "alignment": TA_RIGHT}),
        "vpravo": ParagraphStyle("vpravo", **{**z, "alignment": TA_RIGHT}),
        "vpravo_tucne": ParagraphStyle("vpravo_tucne", **{**z, "fontName": "Inter-SemiBold", "alignment": TA_RIGHT}),
        "celkem": ParagraphStyle("celkem", **{**z, "fontName": "InterDisplay-Bold", "fontSize": 16,
                                              "leading": 20, "textColor": MODRA, "alignment": TA_RIGHT}),
    }


def _esc(s) -> str:
    return (str(s or "")).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _datum(d) -> str:
    return f"{d.day}. {d.month}. {d.year}" if d else ""


def _strana(st, nadpis, s):
    radky = [Paragraph(nadpis, st["stitek"]), Spacer(0, 3), Paragraph(_esc(s.get("nazev")), st["firma"])]
    adresa = "<br/>".join(_esc(x) for x in (s.get("ulice"), f"{s.get('psc', '')} {s.get('mesto', '')}".strip(),
                                             s.get("zeme") if s.get("zeme") not in (None, "", "CZ", "Česká republika") else "")
                          if x)
    if adresa:
        radky.append(Paragraph(adresa, st["t"]))
    ident = []
    if s.get("ico"):
        ident.append(f"IČO: {_esc(s['ico'])}")
    if s.get("dic"):
        ident.append(f"DIČ: {_esc(s['dic'])}")
    if ident:
        radky += [Spacer(0, 4), Paragraph("&nbsp;&nbsp;·&nbsp;&nbsp;".join(ident), st["t"])]
    return radky


def _qr(text, velikost=30 * mm):
    w = QrCodeWidget(text, barLevel="M")
    x1, y1, x2, y2 = w.getBounds()
    d = Drawing(velikost, velikost, transform=[velikost / (x2 - x1), 0, 0, velikost / (y2 - y1), 0, 0])
    d.add(w)
    return d


def generuj(data: dict) -> bytes:
    _fonty()
    st = _styly()
    buf = BytesIO()
    dod, odb = data["dodavatel"], data["odberatel"]
    platce = dod.get("platce_dph", True)
    sirka = A4[0] - 36 * mm - 12   # minus vnitřní okraj rámce (2 × 6 pt)

    def stranka(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(ORANZOVA)
        canvas.rect(0, A4[1] - 4 * mm, A4[0], 4 * mm, stroke=0, fill=1)
        canvas.setFont("Inter-Regular", 7)
        canvas.setFillColor(SEDA)
        pata = "  ·  ".join(x for x in (dod.get("zapis"), dod.get("email"), dod.get("telefon"), dod.get("web")) if x)
        canvas.drawString(18 * mm, 10 * mm, pata[:150])
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"{data.get('cislo') or 'KONCEPT'}  ·  strana {doc.page}")
        if data.get("koncept") or data.get("storno"):
            canvas.setFont("InterDisplay-Bold", 90)
            canvas.setFillColor(colors.Color(0.94, 0.51, 0.09, alpha=0.12))
            canvas.translate(A4[0] / 2, A4[1] / 2)
            canvas.rotate(35)
            canvas.drawCentredString(0, 0, "STORNO" if data.get("storno") else "KONCEPT")
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=18 * mm,
                            title=f"Faktura {data.get('cislo') or 'koncept'}", author=dod.get("nazev", ""))
    obsah = []

    # --- hlavička: logo | název dokladu + číslo ---
    logo = ""
    if data.get("logo_path") and Path(data["logo_path"]).exists():
        img = Image(data["logo_path"])
        pomer = img.imageHeight / img.imageWidth
        img.drawWidth, img.drawHeight = 62 * mm, 62 * mm * pomer
        logo = img
    nazev = "Faktura – daňový doklad" if platce else "Faktura"
    hlava = Table([[logo, [Paragraph(nazev, st["nadpis"]), Spacer(0, 2),
                           Paragraph(_esc(data.get("cislo")) or "koncept", st["cislo"])]]],
                  colWidths=[sirka * 0.5, sirka * 0.5])
    hlava.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    obsah += [hlava, Spacer(0, 8 * mm)]

    # --- strany ---
    strany = Table([[_strana(st, "DODAVATEL", dod), _strana(st, "ODBĚRATEL", odb)]],
                   colWidths=[sirka * 0.5, sirka * 0.5])
    strany.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (0, 0), 0), ("LEFTPADDING", (1, 0), (1, 0), 10),
        ("BACKGROUND", (1, 0), (1, 0), PODKLAD),
        ("TOPPADDING", (1, 0), (1, 0), 8), ("BOTTOMPADDING", (1, 0), (1, 0), 10),
    ]))
    obsah += [strany, Spacer(0, 6 * mm)]

    # --- data a platba ---
    def blok(polozky):
        return [[Paragraph(k, st["mala"]), Paragraph(v, st["tucne"])] for k, v in polozky if v]

    vlevo = blok([
        ("Datum vystavení", _datum(data.get("datum_vystaveni"))),
        ("Datum zdan. plnění (DUZP)", _datum(data.get("duzp")) if platce else ""),
        ("Datum splatnosti", _datum(data.get("datum_splatnosti"))),
        ("Forma úhrady", _esc(data.get("forma_uhrady"))),
        ("Zakázka / objednávka", _esc(data.get("zakazka"))),
    ])
    vpravo = blok([
        ("Číslo účtu", _esc(data.get("cislo_uctu"))),
        ("IBAN", _esc(iban_formatovany(data.get("iban", "")))),
        ("SWIFT", _esc(data.get("swift"))),
        ("Variabilní symbol", _esc(data.get("vs"))),
        ("Konstantní symbol", _esc(data.get("ks"))),
    ])
    radku = max(len(vlevo), len(vpravo))
    vlevo += [["", ""]] * (radku - len(vlevo))
    vpravo += [["", ""]] * (radku - len(vpravo))
    udaje = Table([l + [""] + p for l, p in zip(vlevo, vpravo)],
                  colWidths=[sirka * 0.22, sirka * 0.26, sirka * 0.04, sirka * 0.16, sirka * 0.32])
    udaje.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))
    obsah += [udaje, Spacer(0, 6 * mm)]

    if data.get("uvodni_text"):
        obsah += [Paragraph(_esc(data["uvodni_text"]).replace("\n", "<br/>"), st["t"]), Spacer(0, 4 * mm)]

    # --- položky ---
    hlavicka = ["Popis", "Množství", "Cena za MJ"] + (["DPH"] if platce else []) + ["Celkem" + (" bez DPH" if platce else "")]
    radky = [[Paragraph(h, st["stitek"] if i == 0 else ParagraphStyle("x", parent=st["stitek"], alignment=TA_RIGHT))
              for i, h in enumerate(hlavicka)]]
    for p in data["polozky"]:
        r = [Paragraph(_esc(p["popis"]).replace("\n", "<br/>"), st["t"]),
             Paragraph(f"{mnozstvi(p['mnozstvi'])}&nbsp;{_esc(p.get('mj'))}", st["vpravo"]),
             Paragraph(kc(p["cena_mj"]), st["vpravo"])]
        if platce:
            r.append(Paragraph(f"{mnozstvi(p['sazba'])}&nbsp;%", st["vpravo"]))
        r.append(Paragraph(kc(p["zaklad"]), st["vpravo_tucne"]))
        radky.append(r)
    sloupce = [0.46, 0.13, 0.15, 0.08, 0.18] if platce else [0.52, 0.14, 0.16, 0.18]
    tab = Table(radky, colWidths=[sirka * s for s in sloupce], repeatRows=1)
    tab.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), 1, MODRA),
        ("LINEBELOW", (0, 1), (-1, -1), 0.5, LINKA),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (0, -1), 0), ("RIGHTPADDING", (-1, 0), (-1, -1), 0),
    ]))
    obsah += [tab, Spacer(0, 5 * mm)]

    # --- rekapitulace + QR ---
    souhrn = []
    if platce and data.get("rozpis"):
        souhrn.append([Paragraph("Sazba", st["stitek"]), Paragraph("Základ", st["stitek"]),
                       Paragraph("DPH", st["stitek"]), Paragraph("Celkem", st["stitek"])])
        for r in data["rozpis"]:
            souhrn.append([Paragraph(f"{mnozstvi(r['sazba'])} %", st["t"]), Paragraph(kc(r["zaklad"]), st["vpravo"]),
                           Paragraph("—" if data.get("prenesena") else kc(r["dph"]), st["vpravo"]),
                           Paragraph(kc(r["celkem"]), st["vpravo"])])
    rekap = Table(souhrn, colWidths=[sirka * 0.52 * w for w in (0.17, 0.29, 0.25, 0.29)]) if souhrn else Spacer(0, 0)
    if souhrn:
        rekap.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 0.5, LINKA), ("LEFTPADDING", (0, 0), (0, -1), 0),
                                   ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))

    celkem = [Paragraph("CELKEM K ÚHRADĚ", ParagraphStyle("ck", parent=st["stitek"], alignment=TA_RIGHT)),
              Spacer(0, 2), Paragraph(kc(data["celkem"], "Kč"), st["celkem"])]

    qr = ""
    if data.get("iban") and data["celkem"] > 0 and not data.get("koncept") and not data.get("storno"):
        qr = [_qr(spd(data["iban"], data["celkem"], vs=data.get("vs", ""), splatnost=data.get("datum_splatnosti"),
                      zprava=f"Faktura {data.get('cislo', '')}")),
              Paragraph("QR Platba", ParagraphStyle("q", parent=st["mala"], alignment=1))]

    spodek = Table([[rekap, qr, celkem]], colWidths=[sirka * 0.52, 34 * mm, sirka * 0.48 - 34 * mm])
    spodek.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (0, 0), 0),
                                ("RIGHTPADDING", (-1, 0), (-1, 0), 0), ("ALIGN", (1, 0), (1, 0), "CENTER")]))
    obsah.append(KeepTogether([spodek]))

    # --- zákonné texty ---
    texty = []
    if data.get("prenesena"):
        texty.append("Daň odvede zákazník – režim přenesení daňové povinnosti dle § 92a zákona č. 235/2004 Sb., o DPH.")
    if not platce:
        texty.append("Dodavatel není plátcem DPH.")
    if data.get("poznamka"):
        texty.append(_esc(data["poznamka"]).replace("\n", "<br/>"))
    if texty:
        obsah += [Spacer(0, 6 * mm)] + [Paragraph(t, st["t"]) for t in texty]
    if data.get("vystavil"):
        obsah += [Spacer(0, 6 * mm), Paragraph(f"Vystavil: {_esc(data['vystavil'])}", st["mala"])]

    doc.build(obsah, onFirstPage=stranka, onLaterPages=stranka)
    return buf.getvalue()
