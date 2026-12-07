from django.urls import path

from . import views

urlpatterns = [
    path("", views.prehled, name="prehled"),
    path("firma/", views.prepni_firmu, name="prepni_firmu"),
]
