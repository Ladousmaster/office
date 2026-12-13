from django.contrib import admin

from .models import Zakazka


@admin.register(Zakazka)
class ZakazkaAdmin(admin.ModelAdmin):
    list_display = ("kod", "nazev", "odberatel", "stav", "rozpocet", "firma")
    list_filter = ("firma", "stav")
    search_fields = ("kod", "nazev")
