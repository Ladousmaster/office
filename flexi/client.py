"""
Tenký klient pro ABRA Flexi REST API.

Jeden server, víc firem: FlexiClient()            -> operace nad serverem (seznam firem)
                         FlexiClient("kod_firmy") -> operace nad konkrétní firmou
"""
import logging
import warnings
from urllib.parse import quote

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter

log = logging.getLogger(__name__)


class PripichnutyCertifikat(HTTPAdapter):
    """
    Věří jen certifikátu s daným SHA-256 otiskem (FLEXI_CERT_SHA256) – pro self-signed certifikát Flexi,
    dokud nebude Let's Encrypt. Ověření se NEVYPÍNÁ: místo CA a jména serveru se vždy porovná otisk,
    jiný certifikát (i platný od CA) spojení shodí. Otisk musí pocházet přímo ze serveru, ne přes síť.
    """

    def __init__(self, otisk: str, **kw):
        self.otisk = otisk.replace(":", "").strip().lower()
        if len(self.otisk) != 64 or any(c not in "0123456789abcdef" for c in self.otisk):
            raise ValueError("FLEXI_CERT_SHA256 musí být SHA-256 otisk (64 hex znaků).")
        super().__init__(**kw)

    def build_connection_pool_key_attributes(self, request, verify, cert=None):
        host, kw = super().build_connection_pool_key_attributes(request, False, cert)
        kw["assert_fingerprint"] = self.otisk
        return host, kw

    def send(self, request, **kw):
        kw["verify"] = False  # CA/jméno nahrazuje kontrola otisku v build_connection_pool_key_attributes
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return super().send(request, **kw)


class FlexiError(Exception):
    pass


class FlexiClient:
    def __init__(self, firma_kod: str | None = None):
        self.base = settings.FLEXI_URL.rstrip("/")
        self.firma_kod = firma_kod
        self.session = requests.Session()
        self.session.auth = (settings.FLEXI_USER, settings.FLEXI_PASSWORD)
        self.session.verify = settings.FLEXI_VERIFY_SSL
        if getattr(settings, "FLEXI_CERT_SHA256", ""):
            self.session.mount(self.base + "/", PripichnutyCertifikat(settings.FLEXI_CERT_SHA256))
        self.session.headers.update({"Accept": "application/json"})

    # --- interní ---------------------------------------------------------
    def _url(self, path: str) -> str:
        if self.firma_kod:
            return f"{self.base}/c/{self.firma_kod}/{path.lstrip('/')}"
        return f"{self.base}/{path.lstrip('/')}"

    def _volej(self, metoda: str, path: str, **kw) -> requests.Response:
        url = self._url(path)
        try:
            r = self.session.request(metoda, url, timeout=settings.FLEXI_TIMEOUT, **kw)
        except requests.exceptions.SSLError as e:
            raise FlexiError(f"Flexi: certifikát serveru neprošel ověřením ({e.__class__.__name__}).") from e
        except requests.RequestException as e:
            raise FlexiError(f"Spojení s Flexi selhalo: {e}") from e
        if r.status_code == 401:
            raise FlexiError("Flexi: neplatné jméno nebo heslo (401).")
        if r.status_code == 403:
            raise FlexiError("Flexi: API uživatel nemá oprávnění (403).")
        return r

    def _get(self, path: str, **params) -> dict:
        r = self._volej("GET", path, params=params)
        if not r.ok:
            raise FlexiError(f"Flexi vrátilo {r.status_code}: {r.text[:300]}")
        return r.json()

    def stahni(self, path: str, **params) -> bytes:
        """GET binárního obsahu, např. stahni("faktura-vydana/123.pdf") → PDF tiskovým formulářem ABRY."""
        r = self._volej("GET", path, params=params, headers={"Accept": "*/*"})
        if not r.ok:
            raise FlexiError(f"Flexi vrátilo {r.status_code}: {r.text[:300]}")
        return r.content

    @staticmethod
    def _chyby(data: dict) -> str:
        w = data.get("winstrom", data)
        texty = []
        for res in w.get("results", []) or []:
            for e in res.get("errors", []) or []:
                texty.append(e.get("message", str(e)))
        return "; ".join(texty) or str(w.get("message", ""))[:500]

    def zapis(self, evidence: str, zaznam: dict, dry_run=False) -> str:
        """POST jednoho záznamu, vrací jeho id. Při chybě FlexiError s textem od Flexi."""
        if not self.firma_kod:
            raise FlexiError("Pro zápis je potřeba kód firmy.")
        r = self._volej("POST", f"{evidence}.json", params={"dry-run": "true"} if dry_run else None,
                        json={"winstrom": {"@version": "1.0", evidence: [zaznam]}})
        try:
            data = r.json()
        except ValueError:
            raise FlexiError(f"Flexi vrátilo {r.status_code}: {r.text[:300]}")
        w = data.get("winstrom", {})
        if not r.ok or str(w.get("success", "")).lower() != "true":
            raise FlexiError(self._chyby(data) or f"HTTP {r.status_code}")
        res = (w.get("results") or [{}])[0]
        return str(res.get("id", ""))

    def priloha(self, evidence: str, zaznam_id: str, nazev: str, obsah: bytes, typ="application/pdf"):
        r = self._volej("PUT", f"{evidence}/{zaznam_id}/prilohy/new/{quote(nazev)}",
                        data=obsah, headers={"Content-Type": typ})
        if not r.ok:
            raise FlexiError(f"Příloha: Flexi vrátilo {r.status_code}: {r.text[:300]}")

    def najdi(self, evidence: str, filtr: str, pole: str = "id,kod") -> list[dict]:
        """Filtr ve syntaxi Flexi, např. "ic = '12345678'". Hodnoty musí být ošetřené přes hodnota()."""
        return self.evidence(f"{evidence}/({quote(filtr, safe='')})", detail=f"custom:{pole}", limit=20)

    @staticmethod
    def hodnota(s: str) -> str:
        """Hodnota do filtru Flexi v apostrofech – apostrofy a zpětná lomítka pryč, ať nejde filtr rozbít."""
        return "'" + str(s).replace("\\", "").replace("'", "") + "'"

    # --- server ----------------------------------------------------------
    def seznam_firem(self) -> list[dict]:
        """GET /c.json – firmy, ke kterým má API uživatel přístup."""
        data = self._get("c.json")
        firmy = data.get("companies", {}).get("company", [])
        if isinstance(firmy, dict):  # jediná firma přijde jako objekt, ne seznam
            firmy = [firmy]
        return firmy

    # --- firma -----------------------------------------------------------
    def evidence(self, nazev: str, **params) -> list[dict]:
        """Např. evidence('adresar', limit=10) -> GET /c/<kod>/adresar.json"""
        if not self.firma_kod:
            raise FlexiError("Pro práci s evidencí je potřeba kód firmy.")
        data = self._get(f"{nazev}.json", **params)
        klic = nazev.split("/")[0]
        return data.get("winstrom", {}).get(klic, [])
