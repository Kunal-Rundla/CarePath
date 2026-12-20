from django.urls import path

from . import views

urlpatterns = [
    path("", views.lab_dashboard),
    path("orders/<int:order_pk>/status/", views.update_status),
    path("orders/<int:order_pk>/report/", views.upload_report),
]