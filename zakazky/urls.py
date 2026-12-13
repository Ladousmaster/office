from django.urls import path

from . import views

app_name = "zakazky"
urlpatterns = [
    path("", views.seznam, name="seznam"),
    path("nova/", views.nova, name="nova"),
    path("abra/", views.nacist_abra, name="nacist_abra"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/upravit/", views.upravit, name="upravit"),
    path("<int:pk>/priradit/", views.priradit, name="priradit"),
]
