from allauth.mfa.models import Authenticator
from django.shortcuts import redirect

from .models import Firma

SESSION_KEY = "aktivni_firma_id"

# cesty dostupné i bez nastaveného 2FA (přihlášení, odhlášení, samotné nastavení 2FA)
POVOLENO_BEZ_2FA = ("/accounts/", "/static/")


class Vynutit2FAMiddleware:
    """Přihlášený uživatel bez TOTP je přesměrován na jeho nastavení – nikam jinam se nedostane."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if (
            user is not None
            and user.is_authenticated
            and not request.path.startswith(POVOLENO_BEZ_2FA)
            and not Authenticator.objects.filter(user=user, type=Authenticator.Type.TOTP).exists()
        ):
            return redirect("mfa_activate_totp")
        return self.get_response(request)


class AktivniFirmaMiddleware:
    """
    Do request.firma nastaví firmu, ve které uživatel právě pracuje.
    - jen firmy, kde má uživatel členství (nikdy jinou, ani podvrženým ID v session)
    - má-li jedinou firmu, vybere se automaticky
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.firma = None
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            firmy = user.firmy()
            firma_id = request.session.get(SESSION_KEY)
            firma = firmy.filter(pk=firma_id).first() if firma_id else None
            if firma is None and firmy.count() == 1:
                firma = firmy.first()
                request.session[SESSION_KEY] = firma.pk
            request.firma = firma
        return self.get_response(request)


def nastav_aktivni_firmu(request, firma_id):
    """Volá se z přepínače firem. Vrací True, pokud uživatel do firmy smí."""
    try:
        firma_id = int(firma_id)
    except (TypeError, ValueError):
        return False
    firma = request.user.firmy().filter(pk=firma_id).first()
    if firma is None:
        return False
    request.session[SESSION_KEY] = firma.pk
    request.firma = firma
    return True
