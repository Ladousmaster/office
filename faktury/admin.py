from django.contrib import admin

from .models import CiselnaRada, FakturacniUdaje, Faktura, Odberatel, Polozka


class PolozkaInline(admin.TabularInline):
    model = Polozka
    extra = 0


@admin.register(Faktura)
class FakturaAdmin(admin.ModelAdmin):
    list_display = ("cislo", "firma", "odberatel", "datum_vystaveni", "datum_splatnosti", "celkem", "stav")
    list_filter = ("firma", "stav")
    search_fields = ("cislo", "odberatel__nazev", "zakazka")
    inlines = [PolozkaInline]
    readonly_fields = ("dodavatel_udaje", "odberatel_udaje", "vystaveno", "odeslano", "odeslano_komu")

    def has_delete_permission(self, request, obj=None):
        return bool(obj and obj.stav == Faktura.Stav.KONCEPT and request.user.is_superuser)


admin.site.register(Odberatel)
admin.site.register(CiselnaRada)
admin.site.register(FakturacniUdaje)


from .models import SablonaFaktury  # noqa: E402


@admin.register(SablonaFaktury)
class SablonaFakturyAdmin(admin.ModelAdmin):
    list_display = ("nazev", "odberatel", "perioda", "dalsi_vystaveni", "aktivni", "firma")
    list_filter = ("firma", "perioda", "aktivni")
