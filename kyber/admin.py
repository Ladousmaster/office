from django.contrib import admin

from .models import (Dodavatel, Dokument, Incident, Nastaveni, Opatreni, Osoba, PrehledVerze, Registrace, Riziko,
                     Skoleni, Ukol)


@admin.register(Registrace)
class RegistraceAdmin(admin.ModelAdmin):
    list_display = ("nazev", "ico", "cj_rozhodnuti", "datum_doruceni", "rezim", "firma")


@admin.register(Opatreni)
class OpatreniAdmin(admin.ModelAdmin):
    list_display = ("kod", "stav", "priorita", "termin", "odpovedna", "firma")
    list_filter = ("firma", "stav", "oblast", "povinne")


@admin.register(Dokument)
class DokumentAdmin(admin.ModelAdmin):
    list_display = ("nazev", "druh", "datum", "firma")
    list_filter = ("firma", "druh")


for m in (Osoba, Ukol, Riziko, Incident, Skoleni, Dodavatel, PrehledVerze, Nastaveni):
    admin.site.register(m)
