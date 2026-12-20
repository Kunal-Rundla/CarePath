from datetime import time

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from appointments.models import Appointment
from config.factories import future_date, make_doctor, make_patient, make_user
from patients.models import Patient
from pharmacy.models import Prescription, PrescriptionItem
from visits.services import create_walk_in_visit

User = get_user_model()


class SignUpTests(TestCase):
    def data(self, **changes):
        data = {
            "username": "newpatient",
            "password1": "CarePath#2026x",
            "password2": "CarePath#2026x",
            "full_name": "Anita Verma",
            "date_of_birth": "1995-05-05",
            "gender": "FEMALE",
            "phone_number": "9000000777",
            "address": "",
            "emergency_contact_name": "",
            "emergency_contact_phone": "",
        }
        data.update(changes)
        return data

    def test_sign_up_creates_a_linked_patient_account(self):
        response = self.client.post("/patient/signup/", self.data())
        self.assertRedirects(response, "/patient/", fetch_redirect_response=False)

        user = User.objects.get(username="newpatient")
        patient = Patient.objects.get(user=user)
        self.assertEqual(user.role, "PATIENT")
        self.assertEqual(patient.registration_source, "ONLINE")
        self.assertEqual(patient.phone_number, "9000000777")
        self.assertTrue(patient.patient_id.startswith("CP-"))

    def test_a_visitor_cannot_choose_their_own_role(self):
        self.client.post("/patient/signup/", self.data(role="ADMIN"))
        self.assertEqual(User.objects.get(username="newpatient").role, "PATIENT")

    def test_a_probable_existing_patient_is_sent_to_the_reception(self):
        existing = make_patient(name="Anita Verma", phone_number="9000000777")

        response = self.client.post("/patient/signup/", self.data())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "We may already have a record")
        self.assertNotContains(response, existing.patient_id)
        self.assertFalse(User.objects.filter(username="newpatient").exists())

    def test_two_passwords_that_do_not_match_are_refused(self):
        response = self.client.post("/patient/signup/", self.data(password2="Different#2026x"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="newpatient").exists())

    def test_a_weak_password_is_refused(self):
        response = self.client.post(
            "/patient/signup/", self.data(password1="12345678", password2="12345678")
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="newpatient").exists())


class PatientIsolationTests(TestCase):
    def setUp(self):
        self.doctor = make_doctor("dr_a")
        self.receptionist = make_user("rec1", "RECEPTIONIST")
        self.alice = make_patient("Alice", with_login=True)
        self.bob = make_patient("Bob", with_login=True)

    def bobs_appointment(self):
        return Appointment.objects.create(
            patient=self.bob,
            doctor=self.doctor,
            appointment_date=future_date(3),
            start_time=time(10, 0),
            end_time=time(10, 15),
        )

    def bobs_released_prescription(self, released=True):
        visit = create_walk_in_visit(
            patient=self.bob, doctor=self.doctor, checked_in_by=self.receptionist
        )
        prescription = Prescription.objects.create(
            visit=visit, released_at=timezone.now() if released else None
        )
        PrescriptionItem.objects.create(prescription=prescription, medicine_name="Paracetamol")
        return visit

    def test_a_patient_cannot_cancel_another_patients_appointment(self):
        appointment = self.bobs_appointment()
        self.client.force_login(self.alice.user)

        response = self.client.post(f"/patient/appointments/{appointment.pk}/cancel/")

        self.assertEqual(response.status_code, 404)
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, "BOOKED")

    def test_a_patient_can_cancel_their_own_appointment(self):
        appointment = self.bobs_appointment()
        self.client.force_login(self.bob.user)

        response = self.client.post(f"/patient/appointments/{appointment.pk}/cancel/")

        self.assertEqual(response.status_code, 302)
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, "CANCELLED")

    def test_a_patient_can_open_their_own_prescription(self):
        visit = self.bobs_released_prescription()
        self.client.force_login(self.bob.user)
        response = self.client.get(f"/patient/prescription/{visit.pk}/")
        self.assertContains(response, "Paracetamol")

    def test_a_patient_cannot_open_someone_elses_prescription(self):
        visit = self.bobs_released_prescription()
        self.client.force_login(self.alice.user)
        response = self.client.get(f"/patient/prescription/{visit.pk}/")
        self.assertEqual(response.status_code, 404)

    def test_a_prescription_the_doctor_has_not_released_is_hidden(self):
        visit = self.bobs_released_prescription(released=False)
        self.client.force_login(self.bob.user)
        response = self.client.get(f"/patient/prescription/{visit.pk}/")
        self.assertEqual(response.status_code, 404)
