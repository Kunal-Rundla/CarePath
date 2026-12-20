from django.urls import path

from . import views

urlpatterns = [
    path("<int:visit_pk>/", views.consultation_detail),
    path("<int:visit_pk>/lab/<int:order_pk>/cancel/", views.cancel_lab_order),
]