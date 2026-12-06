"""
Tenký klient pro ABRA Flexi REST API.

Jeden server, víc firem: FlexiClient()            -> operace nad serverem (seznam firem)
                         FlexiClient("kod_firmy") -> operace nad konkrétní firmou
"""
import logging

import requests
from django.conf import settings

log = logging.getLogger(__name__)


class FlexiError(Exception):
    pass


class FlexiClient:
    def __init__(self, firma_kod: str | None = None):
        self.base = settings.FLEXI_URL.rstrip("/")
        self.firma_kod = firma_kod
        self.session = requests.Session()
        self.session.auth = (settings.FLEXI_USER, settings.FLEXI_PASSWORD)
        self.session.verify = settings.FLEXI_VERIFY_SSL
        self.session.headers.update({"Accept": "application/json"})

    # --- interní ---------------------------------------------------------
    def _url(self, path: str) -> str:
        if self.firma_kod:
            return f"{self.base}/c/{self.firma_kod}/{path.lstrip('/')}"
        return f"{self.base}/{path.lstrip('/')}"

    def _get(self, path: str, **params) -> dict:
        url = self._url(path)
        try:
            r = self.session.get(url, params=params, timeout=settings.FLEXI_TIMEOUT)
        except requests.RequestException as e:
            raise FlexiError(f"Spojení s Flexi selhalo: {e}") from e
        if r.status_code == 401:
            raise FlexiError("Flexi: neplatné jméno nebo heslo (401).")
        if not r.ok:
            raise FlexiError(f"Flexi vrátilo {r.status_code}: {r.text[:300]}")
        return r.json()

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
        return data.get("winstrom", {}).get(nazev, [])
