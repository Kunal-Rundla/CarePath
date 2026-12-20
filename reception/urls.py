from django.urls import path
from . import views

app_name = "reception"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("register/", views.register_patient, name="register_patient"),
    path("patients/", views.patient_search, name="patient_search"),
    path("doctors/", views.doctors_today, name="doctors_today"),

path(
    "doctors/<int:doctor_id>/status/",
    views.update_doctor_status,
    name="update_doctor_status",
),
   path("book/<int:patient_pk>/", views.appointment_booking, name="appointment_booking"),
path("book/<int:patient_pk>/create/", views.create_appointment, name="create_appointment"),
path("appointments/<int:appointment_id>/cancel/", views.cancel_appointment, name="cancel_appointment"),
path("appointments/", views.appointments_by_date, name="appointments_by_date"),
path("appointments/<int:appointment_id>/check-in/", views.appointment_check_in, name="appointment_check_in"),
path("walk-in/<int:patient_pk>/", views.walk_in_visit, name="walk_in_visit"),
path("visits/<int:visit_pk>/slip/", views.visit_slip, name="visit_slip"),
path("qr/", views.checkin_qr_page, name="checkin_qr_page"),
path("qr.svg", views.checkin_qr_image, name="checkin_qr_image"),
]