from django import template

from faktury.cesko import kc as _kc
from faktury.cesko import mnozstvi as _mn

register = template.Library()


@register.filter
def kc(castka, mena=""):
    """{{ castka|kc }} → 12 345,60   {{ castka|kc:"Kč" }} → 12 345,60 Kč"""
    if castka is None or castka == "":
        return "—"
    return _kc(castka, mena or None)


@register.filter
def mnozstvi(m):
    return _mn(m) if m not in (None, "") else ""


@register.filter
def get_item(slovnik, klic):
    """{{ pocty|get_item:k }} – hodnota ze slovníku podle proměnné."""
    try:
        return slovnik.get(klic)
    except AttributeError:
        pass
    try:
        return slovnik[klic]          # formulář → BoundField
    except (KeyError, TypeError):
        return None


@register.filter
def split(text, sep=None):
    """{% for x in "a b c"|split %}"""
    return text.split(sep)
