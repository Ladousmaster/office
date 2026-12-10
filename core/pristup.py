"""Kontrola přístupu k modulům – na serveru, ne jen schováním odkazu v menu."""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

from .models import Clenstvi

ZAPIS = {Clenstvi.Role.ADMIN, Clenstvi.Role.UCETNI}


def muze_zapisovat(request) -> bool:
    return request.firma is not None and request.user.role_ve_firme(request.firma) in ZAPIS


def modul_vyzadovan(kod: str, zapis: bool = False):
    """
    @modul_vyzadovan("faktury")              – čtení
    @modul_vyzadovan("faktury", zapis=True)  – změny (role správce nebo účetní)
    """
    def deco(view):
        @wraps(view)
        @login_required
        def wrapper(request, *args, **kwargs):
            if request.firma is None:
                messages.warning(request, "Nejdřív vyberte firmu.")
                return redirect("prehled")
            if not request.firma.ma_modul(kod):
                messages.info(request, f"Firma {request.firma} tento modul nemá.")
                return redirect("prehled")
            if zapis and not muze_zapisovat(request):
                raise PermissionDenied("Na tuto akci nemáte oprávnění (jen čtení).")
            return view(request, *args, **kwargs)
        return wrapper
    return deco
