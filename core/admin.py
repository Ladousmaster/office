from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Clenstvi, Firma, User


class ClenstviInline(admin.TabularInline):
    model = Clenstvi
    extra = 0


@admin.register(User)
class OfficeUserAdmin(UserAdmin):
    inlines = [ClenstviInline]


@admin.register(Firma)
class FirmaAdmin(admin.ModelAdmin):
    list_display = ("nazev", "ico", "flexi_kod", "email_faktury", "aktivni")
    list_filter = ("aktivni",)
    search_fields = ("nazev", "ico", "flexi_kod")
    inlines = [ClenstviInline]
