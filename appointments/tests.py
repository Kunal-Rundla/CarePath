from datetime import time, timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from appointments.models import Appointment
from appointments.services import BookingError, book_appointment
from appointments.slots import get_available_slots
from config.factories import add_schedule, future_date, make_doctor, make_patient, make_user
from hospital.models import DoctorLeave
from notifications.models import Notification


class AppointmentTestCase(TestCase):
    def setUp(self):
        self.receptionist = make_user("rec1", "RECEPTIONIST")
        self.doctor = make_doctor()
        self.day = future_date(3)
        add_schedule(self.doctor, self.day, time(10, 0), time(11, 0), 15)

    def book(self, patient, start=time(10, 0)):
        return book_appointment(
            patient=patient,
            doctor=self.doctor,
            on_date=self.day,
            start_time=start,
            booked_by=self.receptionist,
        )


class SlotTests(AppointmentTestCase):
    def test_slots_follow_the_doctors_schedule(self):
        slots = get_available_slots(self.doctor, self.day)
        self.assertEqual(len(slots), 4)
        self.assertEqual(slots[0], (time(10, 0), time(10, 15)))
        self.assertEqual(slots[-1], (time(10, 45), time(11, 0)))

    def test_no_slots_on_a_day_without_a_schedule(self):
        self.assertEqual(get_available_slots(self.doctor, self.day + timedelta(days=1)), [])

    def test_no_slots_when_the_doctor_is_on_leave(self):
        DoctorLeave.objects.create(doctor=self.doctor, date=self.day)
        self.assertEqual(get_available_slots(self.doctor, self.day), [])

    def test_no_slots_in_the_past(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        self.assertEqual(get_available_slots(self.doctor, yesterday), [])

    def test_no_slots_for_an_inactive_doctor(self):
        self.doctor.is_active = False
        self.doctor.save()
        self.assertEqual(get_available_slots(self.doctor, self.day), [])

    def test_a_booked_slot_is_removed_from_the_list(self):
        self.book(make_patient())
        starts = [start for start, end in get_available_slots(self.doctor, self.day)]
        self.assertNotIn(time(10, 0), starts)
        self.assertEqual(len(starts), 3)


class BookingTests(AppointmentTestCase):
    def test_booking_creates_an_appointment_with_a_reference_and_end_time(self):
        appointment = self.book(make_patient())
        self.assertEqual(appointment.reference, f"AP-{appointment.pk:06d}")
        self.assertEqual(appointment.end_time, time(10, 15))
        self.assertEqual(appointment.status, "BOOKED")

    def test_the_same_slot_cannot_be_booked_twice(self):
        self.book(make_patient())
        with self.assertRaises(BookingError):
            self.book(make_patient())

    def test_a_time_outside_the_schedule_is_refused(self):
        with self.assertRaises(BookingError):
            self.book(make_patient(), start=time(9, 0))

    def test_a_patient_cannot_book_the_same_doctor_twice_in_a_day(self):
        patient = make_patient()
        self.book(patient, start=time(10, 0))
        with self.assertRaises(BookingError):
            self.book(patient, start=time(10, 30))

    def test_a_cancelled_slot_can_be_booked_again(self):
        first = self.book(make_patient())
        first.status = Appointment.Status.CANCELLED
        first.save(update_fields=["status"])

        second = self.book(make_patient())
        self.assertEqual(second.status, "BOOKED")

    def test_the_database_itself_blocks_a_duplicate_active_slot(self):
        fields = dict(
            doctor=self.doctor,
            appointment_date=self.day,
            start_time=time(10, 0),
            end_time=time(10, 15),
        )
        Appointment.objects.create(patient=make_patient(), **fields)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Appointment.objects.create(patient=make_patient(), **fields)


class BookingNotificationTests(AppointmentTestCase):
    def test_patient_with_a_login_gets_a_notification(self):
        patient = make_patient(with_login=True)
        self.book(patient)
        count = Notification.objects.filter(user=patient.user, message__icontains="confirmed").count()
        self.assertEqual(count, 1)

    def test_patient_without_a_login_is_booked_and_nothing_breaks(self):
        appointment = self.book(make_patient())
        self.assertEqual(appointment.status, "BOOKED")
        self.assertEqual(Notification.objects.count(), 0)
