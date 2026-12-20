from django.test import TestCase

from config.factories import make_doctor, make_patient, make_user
from notifications.models import Notification
from pharmacy.models import Prescription, PrescriptionItem
from pharmacy.services import PharmacyError, set_prescription_status
from visits.queue import call_next, complete_visit
from visits.services import create_walk_in_visit


class PharmacyFlowTests(TestCase):
    def setUp(self):
        self.receptionist = make_user("rec1", "RECEPTIONIST")
        self.pharmacist = make_user("ph1", "PHARMACIST")
        self.doctor = make_doctor("dr_a")
        self.patient = make_patient(with_login=True)

        self.visit = create_walk_in_visit(
            patient=self.patient,
            doctor=self.doctor,
            checked_in_by=self.receptionist,
        )
        call_next(self.doctor)

        self.prescription = Prescription.objects.create(visit=self.visit)
        PrescriptionItem.objects.create(
            prescription=self.prescription, medicine_name="Paracetamol"
        )

    def release(self):
        complete_visit(self.visit)
        self.prescription.refresh_from_db()

    def test_a_prescription_the_doctor_has_not_released_cannot_be_processed(self):
        with self.assertRaises(PharmacyError):
            set_prescription_status(self.prescription, "PREPARING", self.pharmacist)

    def test_completing_the_consultation_releases_the_prescription(self):
        self.release()
        self.assertIsNotNone(self.prescription.released_at)

        self.visit.refresh_from_db()
        self.assertEqual(self.visit.status, "OPEN")

    def test_status_moves_one_step_at_a_time(self):
        self.release()
        with self.assertRaises(PharmacyError):
            set_prescription_status(self.prescription, "READY", self.pharmacist)
        set_prescription_status(self.prescription, "PREPARING", self.pharmacist)

    def test_ready_notifies_the_patient(self):
        self.release()
        set_prescription_status(self.prescription, "PREPARING", self.pharmacist)
        set_prescription_status(self.prescription, "READY", self.pharmacist)
        self.assertTrue(
            Notification.objects.filter(
                user=self.patient.user, message__contains="ready for pickup"
            ).exists()
        )

    def test_dispensing_records_who_gave_it_and_closes_the_visit(self):
        self.release()
        for status in ("PREPARING", "READY", "DISPENSED"):
            set_prescription_status(self.prescription, status, self.pharmacist)

        self.prescription.refresh_from_db()
        self.visit.refresh_from_db()
        self.assertEqual(self.prescription.dispensed_by, self.pharmacist)
        self.assertIsNotNone(self.prescription.dispensed_at)
        self.assertEqual(self.visit.status, "COMPLETED")

    def test_a_dispensed_prescription_cannot_be_dispensed_again(self):
        self.release()
        for status in ("PREPARING", "READY", "DISPENSED"):
            set_prescription_status(self.prescription, status, self.pharmacist)
        with self.assertRaises(PharmacyError):
            set_prescription_status(self.prescription, "DISPENSED", self.pharmacist)
