from datetime import datetime, time, timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from appointments.models import Appointment
from config.factories import make_doctor, make_patient, make_user
from hospital.models import DoctorLeave
from notifications.models import Notification
from visits.models import Visit
from visits.queue import (
    QueueError,
    call_next,
    complete_visit,
    queue_position,
    recall_visit,
    skip_visit,
)
from visits.services import CheckInError, check_in_appointment, create_walk_in_visit


class VisitTestCase(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.receptionist = make_user("rec1", "RECEPTIONIST")
        self.doctor = make_doctor("dr_a")

    def walk_in(self, patient=None, doctor=None):
        return create_walk_in_visit(
            patient=patient or make_patient(),
            doctor=doctor or self.doctor,
            checked_in_by=self.receptionist,
        )

    def appointment(self, patient=None, doctor=None, start=time(15, 0)):
        end = (datetime.combine(self.today, start) + timedelta(minutes=15)).time()
        return Appointment.objects.create(
            patient=patient or make_patient(),
            doctor=doctor or self.doctor,
            appointment_date=self.today,
            start_time=start,
            end_time=end,
        )

    def aware(self, hour, minute=0):
        return timezone.make_aware(datetime.combine(self.today, time(hour, minute)))


class CheckInTests(VisitTestCase):
    def test_check_in_creates_a_visit_with_the_first_token(self):
        appointment = self.appointment()
        visit = check_in_appointment(appointment, checked_in_by=self.receptionist)

        self.assertEqual(visit.token_number, 1)
        self.assertEqual(visit.visit_id, f"V-{visit.pk:06d}")
        self.assertEqual(visit.source, "APPOINTMENT")
        self.assertEqual(visit.queue_status, "WAITING")

        appointment.refresh_from_db()
        self.assertEqual(appointment.status, "CHECKED_IN")

    def test_the_same_appointment_cannot_be_checked_in_twice(self):
        appointment = self.appointment()
        check_in_appointment(appointment, checked_in_by=self.receptionist)
        with self.assertRaises(CheckInError):
            check_in_appointment(appointment, checked_in_by=self.receptionist)

    def test_an_appointment_for_another_day_is_refused(self):
        appointment = self.appointment()
        appointment.appointment_date = self.today + timedelta(days=1)
        appointment.save()
        with self.assertRaises(CheckInError):
            check_in_appointment(appointment, checked_in_by=self.receptionist)

    def test_a_cancelled_appointment_cannot_be_checked_in(self):
        appointment = self.appointment()
        appointment.status = Appointment.Status.CANCELLED
        appointment.save(update_fields=["status"])
        with self.assertRaises(CheckInError):
            check_in_appointment(appointment, checked_in_by=self.receptionist)

    def test_qr_check_in_is_refused_too_early(self):
        appointment = self.appointment(start=time(15, 0))
        with patch("visits.services.timezone.localtime", return_value=self.aware(9)):
            with self.assertRaises(CheckInError):
                check_in_appointment(
                    appointment,
                    checked_in_by=self.receptionist,
                    method=Visit.CheckInMethod.QR,
                )

    def test_qr_check_in_works_once_the_window_is_open(self):
        appointment = self.appointment(start=time(15, 0))
        with patch("visits.services.timezone.localtime", return_value=self.aware(14, 30)):
            visit = check_in_appointment(
                appointment,
                checked_in_by=self.receptionist,
                method=Visit.CheckInMethod.QR,
            )
        self.assertEqual(visit.check_in_method, "QR")

    def test_manual_check_in_ignores_the_time_window(self):
        appointment = self.appointment(start=time(15, 0))
        with patch("visits.services.timezone.localtime", return_value=self.aware(9)):
            visit = check_in_appointment(appointment, checked_in_by=self.receptionist)
        self.assertEqual(visit.check_in_method, "MANUAL")


class WalkInTests(VisitTestCase):
    def test_tokens_count_up_for_one_doctor(self):
        first = self.walk_in()
        second = self.walk_in()
        self.assertEqual((first.token_number, second.token_number), (1, 2))
        self.assertEqual(first.source, "WALK_IN")

    def test_every_doctor_has_their_own_tokens(self):
        other_doctor = make_doctor("dr_b")
        self.walk_in()
        self.walk_in()
        self.assertEqual(self.walk_in(doctor=other_doctor).token_number, 1)

    def test_a_patient_cannot_have_two_open_visits_with_one_doctor(self):
        patient = make_patient()
        self.walk_in(patient=patient)
        with self.assertRaises(CheckInError):
            self.walk_in(patient=patient)

    def test_a_doctor_on_leave_cannot_take_walk_ins(self):
        DoctorLeave.objects.create(doctor=self.doctor, date=self.today)
        with self.assertRaises(CheckInError):
            self.walk_in()

    def test_a_patient_with_a_booked_appointment_must_check_in_instead(self):
        patient = make_patient()
        self.appointment(patient=patient)
        with self.assertRaises(CheckInError):
            self.walk_in(patient=patient)

    def test_an_inactive_patient_is_refused(self):
        patient = make_patient()
        patient.is_active = False
        patient.save()
        with self.assertRaises(CheckInError):
            self.walk_in(patient=patient)


class QueueTests(VisitTestCase):
    def test_call_next_takes_the_patient_who_joined_first(self):
        first = self.walk_in()
        self.walk_in()
        called = call_next(self.doctor)
        self.assertEqual(called.pk, first.pk)
        self.assertEqual(called.queue_status, "CALLED")

    def test_only_one_patient_can_be_with_the_doctor(self):
        self.walk_in()
        self.walk_in()
        call_next(self.doctor)
        with self.assertRaises(QueueError):
            call_next(self.doctor)

    def test_call_next_with_nobody_waiting_is_an_error(self):
        with self.assertRaises(QueueError):
            call_next(self.doctor)

    def test_doctor_status_follows_the_queue(self):
        visit = self.walk_in()
        call_next(self.doctor)
        self.doctor.refresh_from_db()
        self.assertEqual(self.doctor.current_status, "IN_CONSULTATION")

        complete_visit(visit)
        self.doctor.refresh_from_db()
        self.assertEqual(self.doctor.current_status, "AVAILABLE")

    def test_skip_and_recall(self):
        first = self.walk_in()
        second = self.walk_in()

        call_next(self.doctor)
        skip_visit(first)
        first.refresh_from_db()
        self.assertEqual(first.queue_status, "SKIPPED")

        call_next(self.doctor)
        with self.assertRaises(QueueError):
            recall_visit(first)

        complete_visit(second)
        recall_visit(first)
        first.refresh_from_db()
        self.assertEqual(first.queue_status, "CALLED")

    def test_a_patient_who_was_not_called_cannot_be_completed(self):
        visit = self.walk_in()
        with self.assertRaises(QueueError):
            complete_visit(visit)

    def test_a_simple_visit_is_closed_when_the_consultation_is_completed(self):
        visit = self.walk_in()
        call_next(self.doctor)
        complete_visit(visit)
        visit.refresh_from_db()
        self.assertEqual(visit.queue_status, "DONE")
        self.assertEqual(visit.status, "COMPLETED")

    def test_estimated_wait_counts_the_patients_ahead(self):
        self.walk_in()
        self.walk_in()
        third = self.walk_in()
        self.assertEqual(queue_position(third), (2, 20))

        call_next(self.doctor)
        self.assertEqual(queue_position(third), (2, 20))


class QueueNotificationTests(VisitTestCase):
    def count(self, patient, text):
        return Notification.objects.filter(user=patient.user, message__startswith=text).count()

    def test_called_patient_is_notified_and_near_turn_is_sent_only_once(self):
        patients = [make_patient(with_login=True) for _ in range(4)]
        for patient in patients:
            self.walk_in(patient=patient)
        first, second, third, fourth = patients

        visit_one = Visit.objects.get(patient=first)
        call_next(self.doctor)

        self.assertEqual(self.count(first, "It is your turn"), 1)
        self.assertEqual(self.count(second, "Your turn is near"), 1)
        self.assertEqual(self.count(third, "Your turn is near"), 1)
        self.assertEqual(self.count(fourth, "Your turn is near"), 0)

        complete_visit(visit_one)

        self.assertEqual(self.count(fourth, "Your turn is near"), 1)
        self.assertEqual(self.count(second, "Your turn is near"), 1)
        self.assertEqual(self.count(third, "Your turn is near"), 1)

    def test_skipped_patient_is_asked_to_contact_the_reception(self):
        patient = make_patient(with_login=True)
        visit = self.walk_in(patient=patient)
        call_next(self.doctor)
        skip_visit(visit)
        self.assertEqual(self.count(patient, "You were not present"), 1)
