from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Clenstvi, Firma, FirmaModul, User


class ClenstviInline(admin.TabularInline):
    model = Clenstvi
    extra = 0


class FirmaModulInline(admin.TabularInline):
    model = FirmaModul
    extra = 0
    readonly_fields = ("od",)


@admin.register(User)
class OfficeUserAdmin(UserAdmin):
    inlines = [ClenstviInline]


@admin.register(Firma)
class FirmaAdmin(admin.ModelAdmin):
    list_display = ("nazev", "ico", "flexi_kod", "email_faktury", "moduly_text", "aktivni")
    list_filter = ("aktivni",)
    search_fields = ("nazev", "ico", "flexi_kod")
    inlines = [FirmaModulInline, ClenstviInline]

    @admin.display(description="moduly")
    def moduly_text(self, obj):
        return ", ".join(m.get_kod_display() for m in obj.moduly.filter(aktivni=True)) or "—"

    def has_change_permission(self, request, obj=None):
        # moduly a firmy přiděluje jen superuser
        return request.user.is_superuser

    has_add_permission = has_delete_permission = lambda self, request, obj=None: request.user.is_superuser
