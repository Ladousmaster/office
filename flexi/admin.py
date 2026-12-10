from django.contrib import admin

from .models import FlexiAdresa, FlexiUcet


class UcetInline(admin.TabularInline):
    model = FlexiUcet
    extra = 0
    can_delete = False
    readonly_fields = ("ucet", "iban", "zverejneny")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(FlexiAdresa)
class FlexiAdresaAdmin(admin.ModelAdmin):
    list_display = ("kod", "nazev", "ico", "typ_vztahu", "platce_dph", "nespolehlivy", "zruseno", "firma")
    list_filter = ("firma", "nespolehlivy", "platce_dph", "zruseno")
    search_fields = ("kod", "nazev", "ico", "dic")
    inlines = [UcetInline]

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields]

    def has_add_permission(self, request):
        return False
