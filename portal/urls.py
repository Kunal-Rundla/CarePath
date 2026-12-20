from django.urls import path

from . import views

urlpatterns = [
    path("", views.patient_dashboard),
    path("signup/", views.patient_signup),
        path("book/", views.patient_booking),
    path("book/create/", views.patient_create_appointment),
    path("appointments/<int:appointment_id>/cancel/", views.patient_cancel_appointment),
    path("check-in/", views.patient_check_in),
        path("prescription/<int:visit_pk>/", views.patient_prescription),

]