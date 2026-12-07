from django.urls import NoReverseMatch, reverse

from .moduly import MODULY
from .pristup import muze_zapisovat


def navigace(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    firma = getattr(request, "firma", None)
    polozky = []
    for m in MODULY.values():
        zapnuty = bool(firma and firma.ma_modul(m.kod))
        if not zapnuty and m.dostupny:
            continue                      # nepřidělené moduly v menu nejsou
        url = None
        if zapnuty and m.dostupny and m.url:
            try:
                url = reverse(m.url)
            except NoReverseMatch:
                url = None
        polozky.append({"modul": m, "url": url, "aktivni": bool(url) and request.path.startswith(url),
                        "pripravujeme": not m.dostupny})
    return {
        "nav_moduly": polozky,
        "nav_firmy": list(user.firmy()),
        "nav_firma": firma,
        "nav_zapis": muze_zapisovat(request) if firma else False,
    }
