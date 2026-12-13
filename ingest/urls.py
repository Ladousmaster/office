from django.urls import path

from . import views

app_name = "ingest"
urlpatterns = [
    path("", views.seznam, name="seznam"),
    path("doklad/<int:pk>/", views.doklad, name="doklad"),
    path("nahrat/", views.nahrat, name="nahrat"),
    path("duveryhodni/", views.duveryhodni, name="duveryhodni"),
    path("emaily/", views.zpravy, name="zpravy"),
    path("emaily/<int:pk>/", views.detail, name="detail"),
    path("emaily/<int:pk>/eml/", views.eml, name="eml"),
    path("priloha/<int:pk>/", views.priloha, name="priloha"),
]
