from django.contrib import admin
from django.contrib.auth.decorators import login_required
from django.urls import include, path

admin.site.site_header = "Office – správa"
admin.site.site_title = "Office"
# admin nemá vlastní přihlášení – jde přes allauth (heslo + 2FA)
admin.site.login = login_required(admin.site.login)

urlpatterns = [
    path("", include("core.urls")),
    path("faktury/", include("faktury.urls")),
    path("prijate/", include("ingest.urls")),
    path("zakazky/", include("zakazky.urls")),
    path("kyber/", include("kyber.urls")),
    path("accounts/", include("allauth.urls")),
    path("admin/", admin.site.urls),
]
