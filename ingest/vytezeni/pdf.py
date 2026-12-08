"""Text z PDF a ISDOC vložený do PDF (přílohy PDF / embedded files)."""
import io
import logging
import re

log = logging.getLogger(__name__)

MAX_STRAN = 12


def text(data: bytes, layout: bool = False) -> str:
    import pdfplumber
    try:
        with pdfplumber.open(io.BytesIO(data)) as f:
            stranky = f.pages[:MAX_STRAN]
            t = "\n".join((p.extract_text(layout=layout) or "") for p in stranky)
    except Exception as e:  # poškozené / šifrované PDF
        log.warning("PDF text: %s", e)
        return ""
    if layout:
        t = re.sub(r"[ \t]{3,}", "   ", t)
        t = re.sub(r"\n{3,}", "\n\n", t)
    return t


def vlozene_isdoc(data: bytes) -> list[tuple[str, bytes]]:
    """ISDOC soubory vložené v PDF (tzv. ISDOC v PDF, např. Pohoda, Money, iDoklad)."""
    from pypdf import PdfReader
    try:
        r = PdfReader(io.BytesIO(data))
        nalezene = []
        for jmeno, obsahy in (r.attachments or {}).items():
            if jmeno.lower().endswith((".isdoc", ".isdocx")):
                for obsah in obsahy:
                    nalezene.append((jmeno, obsah))
        return nalezene
    except Exception as e:
        log.warning("PDF přílohy: %s", e)
        return []
