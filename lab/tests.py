import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings

from config.factories import make_doctor, make_patient, make_user
from consultations.models import Consultation
from lab.forms import ReportUploadForm
from lab.models import LabOrder, LabTest
from lab.services import LabError, cancel_order, order_tests, set_order_status
from notifications.models import Notification
from pharmacy.models import Prescription, PrescriptionItem
from pharmacy.services import set_prescription_status
from visits.queue import call_next, complete_visit
from visits.services import create_walk_in_visit

TEST_MEDIA_ROOT = tempfile.mkdtemp()


def tearDownModule():
    shutil.rmtree(TEST_MEDIA_ROOT, ignore_errors=True)


def pdf_file(name="report.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4 dummy report", content_type="application/pdf")


class LabSetupMixin:
    def setUp(self):
        self.receptionist = make_user("rec1", "RECEPTIONIST")
        self.doctor = make_doctor("dr_a")
        self.patient = make_patient(with_login=True)
        self.cbc = LabTest.objects.create(name="CBC")

        self.visit = create_walk_in_visit(
            patient=self.patient,
            doctor=self.doctor,
            checked_in_by=self.receptionist,
        )
        call_next(self.doctor)
        self.visit.refresh_from_db()

    def new_order(self):
        return order_tests(self.visit, [self.cbc], self.doctor.user)[0]

    def make_ready(self, order):
        set_order_status(order, "SAMPLE_COLLECTED")
        set_order_status(order, "PROCESSING")
        return set_order_status(order, "REPORT_READY", report_file=pdf_file())


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class LabFlowTests(LabSetupMixin, TestCase):
    def test_ordering_creates_the_order_and_notifies_the_patient(self):
        orders = order_tests(self.visit, [self.cbc], self.doctor.user)
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0].status, "ORDERED")
        self.assertTrue(
            Notification.objects.filter(user=self.patient.user, message__contains="CBC").exists()
        )

    def test_the_same_test_is_not_ordered_twice(self):
        order_tests(self.visit, [self.cbc], self.doctor.user)
        again = order_tests(self.visit, [self.cbc], self.doctor.user)
        self.assertEqual(again, [])
        self.assertEqual(LabOrder.objects.count(), 1)

    def test_status_moves_one_step_at_a_time(self):
        order = self.new_order()
        with self.assertRaises(LabError):
            set_order_status(order, "REPORT_READY")
        set_order_status(order, "SAMPLE_COLLECTED")
        set_order_status(order, "PROCESSING")

    def test_a_report_file_is_needed_to_mark_a_test_ready(self):
        order = self.new_order()
        set_order_status(order, "SAMPLE_COLLECTED")
        set_order_status(order, "PROCESSING")
        with self.assertRaises(LabError):
            set_order_status(order, "REPORT_READY")

    def test_ready_report_notifies_the_patient(self):
        self.make_ready(self.new_order())
        self.assertTrue(
            Notification.objects.filter(
                user=self.patient.user, message__contains="report is ready"
            ).exists()
        )

    def test_a_test_can_only_be_cancelled_before_the_lab_starts(self):
        order = self.new_order()
        set_order_status(order, "SAMPLE_COLLECTED")
        with self.assertRaises(LabError):
            cancel_order(order)

        other = LabTest.objects.create(name="Urine Routine")
        second = order_tests(self.visit, [other], self.doctor.user)[0]
        cancel_order(second)
        second.refresh_from_db()
        self.assertEqual(second.status, "CANCELLED")

    def test_visit_stays_open_until_the_reports_are_ready(self):
        order = self.new_order()
        complete_visit(self.visit)

        self.visit.refresh_from_db()
        self.assertEqual(self.visit.status, "OPEN")
        self.assertEqual(self.visit.queue_status, "DONE")

        self.make_ready(order)
        self.visit.refresh_from_db()
        self.assertEqual(self.visit.status, "COMPLETED")

    def test_review_after_lab_sends_the_patient_back_to_the_queue(self):
        consultation = Consultation.objects.create(
            visit=self.visit, diagnosis="Fever", review_after_lab=True
        )
        order = self.new_order()
        complete_visit(self.visit)
        self.make_ready(order)

        self.visit.refresh_from_db()
        consultation.refresh_from_db()
        self.assertEqual(self.visit.status, "OPEN")
        self.assertEqual(self.visit.queue_status, "WAITING")
        self.assertFalse(consultation.review_after_lab)
        self.assertTrue(
            Notification.objects.filter(
                user=self.patient.user, message__icontains="review"
            ).exists()
        )

        call_next(self.doctor)
        complete_visit(self.visit)
        self.visit.refresh_from_db()
        self.assertEqual(self.visit.status, "COMPLETED")

    def test_cancelling_every_test_cancels_the_review_and_closes_the_visit(self):
        Consultation.objects.create(visit=self.visit, diagnosis="Fever", review_after_lab=True)
        order = self.new_order()
        complete_visit(self.visit)

        cancel_order(order)
        self.visit.refresh_from_db()
        self.assertEqual(self.visit.status, "COMPLETED")

    def test_visit_closes_only_after_both_lab_and_pharmacy_are_finished(self):
        pharmacist = make_user("ph1", "PHARMACIST")
        prescription = Prescription.objects.create(visit=self.visit)
        PrescriptionItem.objects.create(prescription=prescription, medicine_name="Paracetamol")
        order = self.new_order()
        complete_visit(self.visit)

        for status in ("PREPARING", "READY", "DISPENSED"):
            set_prescription_status(prescription, status, pharmacist)
        self.visit.refresh_from_db()
        self.assertEqual(self.visit.status, "OPEN")

        self.make_ready(order)
        self.visit.refresh_from_db()
        self.assertEqual(self.visit.status, "COMPLETED")


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class ReportDownloadTests(LabSetupMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.order = self.make_ready(self.new_order())

    def get_report(self, user=None):
        self.client.logout()
        if user is not None:
            self.client.force_login(user)
        return self.client.get(f"/reports/{self.order.pk}/")

    def test_the_patient_can_open_their_own_report(self):
        response = self.get_report(self.patient.user)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        content = b"".join(response.streaming_content)
        self.assertTrue(content.startswith(b"%PDF"))

    def test_the_doctor_of_the_visit_can_open_the_report(self):
        response = self.get_report(self.doctor.user)
        self.assertEqual(response.status_code, 200)
        b"".join(response.streaming_content)

    def test_lab_staff_can_open_the_report(self):
        response = self.get_report(make_user("lab1", "LAB_STAFF"))
        self.assertEqual(response.status_code, 200)
        b"".join(response.streaming_content)

    def test_another_patient_gets_a_404(self):
        other = make_patient(with_login=True)
        self.assertEqual(self.get_report(other.user).status_code, 404)

    def test_another_doctor_gets_a_404(self):
        other = make_doctor("dr_b")
        self.assertEqual(self.get_report(other.user).status_code, 404)

    def test_reception_gets_a_404(self):
        self.assertEqual(self.get_report(self.receptionist).status_code, 404)

    def test_a_visitor_who_is_not_logged_in_is_sent_to_the_login_page(self):
        response = self.get_report()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("/accounts/login/"))

    def test_a_report_that_is_not_ready_gives_a_404(self):
        urine = LabTest.objects.create(name="Urine Routine")
        pending = order_tests(self.visit, [urine], self.doctor.user)[0]
        self.client.force_login(make_user("lab1", "LAB_STAFF"))
        self.assertEqual(self.client.get(f"/reports/{pending.pk}/").status_code, 404)


class ReportUploadFormTests(SimpleTestCase):
    def form(self, upload):
        return ReportUploadForm({}, {"report_file": upload})

    def test_a_real_pdf_is_accepted(self):
        self.assertTrue(self.form(SimpleUploadedFile("r.pdf", b"%PDF-1.4 x")).is_valid())

    def test_a_real_png_is_accepted(self):
        self.assertTrue(self.form(SimpleUploadedFile("r.png", b"\x89PNG\r\n\x1a\nxxxx")).is_valid())

    def test_a_text_file_renamed_to_pdf_is_refused(self):
        self.assertFalse(self.form(SimpleUploadedFile("r.pdf", b"just some text")).is_valid())

    def test_an_unknown_file_type_is_refused(self):
        self.assertFalse(self.form(SimpleUploadedFile("r.exe", b"%PDF-1.4 x")).is_valid())

    def test_a_file_bigger_than_5_mb_is_refused(self):
        big = SimpleUploadedFile("r.pdf", b"%PDF" + b"0" * (5 * 1024 * 1024))
        self.assertFalse(self.form(big).is_valid())
