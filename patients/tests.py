from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from config.factories import make_patient
from patients.forms import ReceptionPatientForm
from patients.matching import find_possible_duplicates
from patients.models import Patient, normalize_phone


class PatientIdTests(TestCase):
    def test_patient_id_is_built_from_the_database_number(self):
        patient = make_patient()
        self.assertEqual(patient.patient_id, f"CP-{patient.pk:06d}")

    def test_every_patient_gets_a_different_id(self):
        ids = {make_patient().patient_id for _ in range(5)}
        self.assertEqual(len(ids), 5)


class PhoneAndDateTests(TestCase):
    def test_normalize_phone_removes_symbols_and_country_code(self):
        self.assertEqual(normalize_phone("+91 98765-43210"), "9876543210")
        self.assertEqual(normalize_phone("09876543210"), "9876543210")
        self.assertEqual(normalize_phone("9876543210"), "9876543210")
        self.assertEqual(normalize_phone(""), "")

    def test_saving_a_patient_cleans_the_phone_number(self):
        patient = make_patient(phone_number="+91 98765 43210")
        patient.refresh_from_db()
        self.assertEqual(patient.phone_number, "9876543210")

    def test_date_of_birth_cannot_be_in_the_future(self):
        patient = Patient(
            full_name="Future Baby",
            date_of_birth=timezone.localdate() + timedelta(days=1),
            gender="MALE",
            phone_number="9000000999",
            registration_source="RECEPTION",
        )
        with self.assertRaises(ValidationError) as context:
            patient.full_clean()
        self.assertIn("date_of_birth", context.exception.message_dict)


class DuplicateMatchingTests(TestCase):
    def setUp(self):
        self.existing = make_patient(
            name="Ramesh Kumar",
            phone_number="9000000501",
            date_of_birth=date(1985, 5, 5),
        )

    def data(self, **changes):
        data = {
            "full_name": "Ramesh Kumar",
            "phone_number": "9000000501",
            "date_of_birth": date(1985, 5, 5),
            "dob_is_estimated": False,
        }
        data.update(changes)
        return data

    def test_same_name_and_phone_is_a_match(self):
        matches = find_possible_duplicates(self.data(date_of_birth=date(2000, 1, 1)))
        self.assertEqual(matches, [self.existing])

    def test_name_match_ignores_capital_letters(self):
        matches = find_possible_duplicates(self.data(full_name="ramesh KUMAR"))
        self.assertEqual(matches, [self.existing])

    def test_same_name_and_birth_date_with_another_phone_is_a_match(self):
        matches = find_possible_duplicates(self.data(phone_number="9000000502"))
        self.assertEqual(matches, [self.existing])

    def test_same_phone_and_birth_date_with_another_name_is_a_match(self):
        matches = find_possible_duplicates(self.data(full_name="Someone Else"))
        self.assertEqual(matches, [self.existing])

    def test_family_sharing_a_phone_is_not_a_match(self):
        matches = find_possible_duplicates(
            self.data(full_name="Sunita Kumar", date_of_birth=date(1990, 3, 3))
        )
        self.assertEqual(matches, [])

    def test_estimated_birth_date_only_matches_on_name_and_phone(self):
        matches = find_possible_duplicates(
            self.data(phone_number="9000000502", dob_is_estimated=True)
        )
        self.assertEqual(matches, [])


class RegistrationFormTests(TestCase):
    def valid_data(self, **changes):
        data = {
            "full_name": "  Sita   Devi ",
            "date_of_birth": "1992-02-02",
            "gender": "FEMALE",
            "phone_number": "98765 43210",
            "address": "",
            "emergency_contact_name": "",
            "emergency_contact_phone": "",
        }
        data.update(changes)
        return data

    def test_valid_form_cleans_the_name_and_phone(self):
        form = ReceptionPatientForm(self.valid_data())
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["full_name"], "Sita Devi")
        self.assertEqual(form.cleaned_data["phone_number"], "9876543210")

    def test_short_phone_number_is_refused(self):
        form = ReceptionPatientForm(self.valid_data(phone_number="12345"))
        self.assertFalse(form.is_valid())
        self.assertIn("phone_number", form.errors)

    def test_mobile_number_must_start_with_6_to_9(self):
        form = ReceptionPatientForm(self.valid_data(phone_number="5876543210"))
        self.assertFalse(form.is_valid())
