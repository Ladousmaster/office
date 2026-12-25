from django.urls import path

from . import views

app_name = "faktury"

urlpatterns = [
    path("", views.seznam, name="seznam"),
    path("nova/", views.nova, name="nova"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/upravit/", views.upravit, name="upravit"),
    path("<int:pk>/pdf/", views.pdf, name="pdf"),
    path("<int:pk>/vystavit/", views.vystavit, name="vystavit"),
    path("<int:pk>/odeslat/", views.odeslat, name="odeslat"),
    path("<int:pk>/uhrazeno/", views.uhrazeno, name="uhrazeno"),
    path("<int:pk>/storno/", views.storno, name="storno"),
    path("<int:pk>/smazat/", views.smazat, name="smazat"),
    path("<int:pk>/kopie/", views.kopie, name="kopie"),
    path("sablony/", views.sablony_seznam, name="sablony"),
    path("sablony/<int:pk>/", views.sablona, name="sablona"),
    path("sablony/<int:pk>/faktura/", views.sablona_faktura, name="sablona_faktura"),
    path("sablony/<int:pk>/smazat/", views.sablona_smazat, name="sablona_smazat"),
    path("<int:pk>/sablona/", views.sablona_ze_faktury, name="sablona_ze_faktury"),
    path("odberatele/", views.odberatele, name="odberatele"),
    path("odberatele/abra/", views.odberatele_abra, name="odberatele_abra"),
    path("odberatele/novy/", views.odberatel, name="odberatel_novy"),
    path("odberatele/<int:pk>/", views.odberatel, name="odberatel"),
    path("abra/", views.abra, name="abra"),
    path("abra/<int:flexi_id>/pdf/", views.abra_pdf, name="abra_pdf"),
    path("ares/", views.ares_json, name="ares"),
    path("nastaveni/", views.nastaveni, name="nastaveni"),
]
