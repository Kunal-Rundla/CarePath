from django.urls import path

from . import views

urlpatterns = [
    path("", views.pharmacy_dashboard),
    path("prescriptions/<int:prescription_pk>/status/", views.update_status),
]