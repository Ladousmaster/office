"""Vytěžení obecného PDF lokálním modelem přes Ollama (jen když je nastaveno OLLAMA_URL a OLLAMA_MODEL)."""
import json
import logging

import requests
from django.conf import settings

log = logging.getLogger(__name__)

_R = {"type": ["string", "null"]}
SCHEMA = {
    "type": "object",
    "properties": {
        "dodavatel_nazev": _R, "dodavatel_ico": _R, "dodavatel_dic": _R,
        "platce_dph": {"type": "boolean"},
        "odberatel_ico": _R,
        "cislo_faktury": _R, "variabilni_symbol": _R,
        "datum_vystaveni": _R, "datum_splatnosti": _R, "duzp": _R,
        "prenesena_danova_povinnost": {"type": "boolean"},
        "rozpis_dph": {"type": "array", "items": {"type": "object", "properties": {
            "sazba": {"type": "number"}, "zaklad": {"type": "number"}, "dph": {"type": "number"}},
            "required": ["sazba", "zaklad", "dph"]}},
        "celkem_k_uhrade": {"type": ["number", "null"]},
        "mena": {"type": "string", "enum": ["CZK", "EUR", "USD"]},
        "cislo_uctu": _R, "iban": _R,
    },
}
SCHEMA["required"] = list(SCHEMA["properties"])

PROMPT = (
    "Z textu přijaté faktury vytěž údaje. Dodavatel je ten, kdo fakturu vystavil, odběratel ten, kdo platí.\n"
    "- Datumy ve formátu YYYY-MM-DD, částky jako čísla s desetinnou tečkou.\n"
    "- platce_dph = false, pokud je na faktuře 'Neplátce DPH' nebo dodavatel nemá DIČ; pak je rozpis_dph prázdný.\n"
    "- prenesena_danova_povinnost = true, pokud faktura uvádí přenesení daňové povinnosti (§ 92a, 'daň odvede zákazník').\n"
    "- celkem_k_uhrade je částka, kterou má odběratel skutečně zaplatit.\n"
    "- Co v textu není, vrať jako null. Nic si nevymýšlej a nic nedopočítávej.\n\n"
    "TEXT FAKTURY:\n"
)


def dostupne() -> bool:
    return bool(getattr(settings, "OLLAMA_URL", "") and getattr(settings, "OLLAMA_MODEL", ""))


def _zkrat(text: str, limit: int = 12000) -> str:
    """Začátek (hlavička) + konec (rekapitulace DPH, celkem) – položky uprostřed nejsou potřeba."""
    if len(text) <= limit:
        return text
    return text[: limit * 2 // 3] + "\n[…položky vynechány…]\n" + text[-limit // 3:]


def vytez(text: str) -> dict | None:
    if not dostupne():
        return None
    try:
        r = requests.post(
            settings.OLLAMA_URL.rstrip("/") + "/api/chat", timeout=settings.OLLAMA_TIMEOUT,
            json={"model": settings.OLLAMA_MODEL, "stream": False, "think": False, "format": SCHEMA,
                  "options": {"temperature": 0, "num_ctx": 8192},
                  "messages": [{"role": "user", "content": PROMPT + _zkrat(text)}]},
        )
        r.raise_for_status()
        v = json.loads(r.json()["message"]["content"])
    except Exception as e:
        log.warning("LLM vytěžení selhalo: %s", e)
        return None
    return {
        "dodavatel": {"nazev": v.get("dodavatel_nazev") or "", "ico": v.get("dodavatel_ico") or "",
                      "dic": v.get("dodavatel_dic") or ""},
        "odberatel": {"ico": v.get("odberatel_ico") or ""},
        "cislo_dokladu": v.get("cislo_faktury") or "", "variabilni_symbol": v.get("variabilni_symbol") or "",
        "datum_vystaveni": v.get("datum_vystaveni") or "", "duzp": v.get("duzp") or "",
        "datum_splatnosti": v.get("datum_splatnosti") or "",
        "mena": v.get("mena") or "CZK", "platce_dph": v.get("platce_dph", True),
        "prenesena": bool(v.get("prenesena_danova_povinnost")),
        "rozpis": v.get("rozpis_dph") or [], "k_uhrade": v.get("celkem_k_uhrade"),
        "cislo_uctu": v.get("cislo_uctu") or "", "iban": (v.get("iban") or "").replace(" ", ""),
    }
