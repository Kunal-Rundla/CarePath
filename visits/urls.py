from django.urls import path

from . import views

urlpatterns = [
    path("", views.doctor_queue),
    path("call-next/", views.call_next_patient),
    path("visits/<int:visit_pk>/<str:action>/", views.visit_action),
]
