from django.contrib import admin
from django.db.models import Count

from .models import PrijataZprava, Priloha


class PrilohaInline(admin.TabularInline):
    model = Priloha
    extra = 0
    can_delete = False
    fields = ("nazev", "typ", "velikost", "duplicita", "sha256")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(PrijataZprava)
class PrijataZpravaAdmin(admin.ModelAdmin):
    list_display = ("prijato", "predmet", "odesilatel", "firma", "stav", "pocet_priloh")
    list_filter = ("stav", "firma")
    search_fields = ("predmet", "odesilatel", "message_id", "prilohy__nazev")
    date_hierarchy = "prijato"
    inlines = [PrilohaInline]
    # soubory se zatím jen ukládají; stahování přes chráněný view přijde s modulem faktur
    exclude = ("eml",)

    def get_readonly_fields(self, request, obj=None):
        # vše jen pro čtení, kromě ručního přiřazení firmy u nezařazených
        ro = [f.name for f in self.model._meta.fields if f.name not in ("firma", "eml")]
        return ro + ["pocet_priloh"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_pocet=Count("prilohy"))

    @admin.display(description="příloh", ordering="_pocet")
    def pocet_priloh(self, obj):
        return obj._pocet if hasattr(obj, "_pocet") else obj.prilohy.count()

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if "firma" in form.changed_data:
            # ruční zařazení: přílohy patří stejné firmě, zpráva přestává být „nezařazená“
            obj.prilohy.update(firma=obj.firma)
            if obj.firma and obj.stav == PrijataZprava.Stav.NEZARAZENO:
                obj.stav = (PrijataZprava.Stav.PRIJATO if obj.prilohy.exists()
                            else PrijataZprava.Stav.BEZ_PRILOH)
                obj.save(update_fields=["stav"])

    def has_add_permission(self, request):
        return False


from .models import PrijatyDoklad, TypDokladu  # noqa: E402


@admin.register(TypDokladu)
class TypDokladuAdmin(admin.ModelAdmin):
    list_display = ("kod", "nazev", "druh", "firma", "vychozi", "aktivni")
    list_filter = ("firma", "aktivni")


@admin.register(PrijatyDoklad)
class PrijatyDokladAdmin(admin.ModelAdmin):
    list_display = ("vytvoreno", "dodavatel_nazev", "cislo_dokladu", "k_uhrade", "stav", "zdroj", "flexi_kod", "firma")
    list_filter = ("stav", "zdroj", "firma")
    search_fields = ("dodavatel_nazev", "dodavatel_ico", "cislo_dokladu", "variabilni_symbol", "flexi_kod")
    readonly_fields = [f.name for f in PrijatyDoklad._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


from .models import DuveryhodnyDodavatel  # noqa: E402


@admin.register(DuveryhodnyDodavatel)
class DuveryhodnyDodavatelAdmin(admin.ModelAdmin):
    list_display = ("nazev", "ico", "auto_zapis", "limit", "firma")
    list_filter = ("firma", "auto_zapis")
