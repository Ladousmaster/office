from django.urls import path

from . import views

app_name = "ingest"
urlpatterns = [
    path("", views.seznam, name="seznam"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/eml/", views.eml, name="eml"),
    path("priloha/<int:pk>/", views.priloha, name="priloha"),
]
