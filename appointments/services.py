from django.db import IntegrityError, transaction

from .models import ACTIVE_STATUSES, Appointment
from .slots import get_available_slots
from notifications.services import notify_patient


class BookingError(Exception):
    """Raised when an appointment cannot be booked. The message is safe to show to staff."""


def book_appointment(*, patient, doctor, on_date, start_time, booked_by, reason=""):
    free_slots = dict(get_available_slots(doctor, on_date))
    if start_time not in free_slots:
        raise BookingError("This slot is no longer available. Please choose another slot.")

    already_booked = Appointment.objects.filter(
        patient=patient,
        doctor=doctor,
        appointment_date=on_date,
        status__in=ACTIVE_STATUSES,
    ).exists()
    if already_booked:
        raise BookingError(
            "This patient already has an appointment with this doctor on this date."
        )
    
    try:
         with transaction.atomic():
            appointment = Appointment.objects.create(
                patient=patient,
                doctor=doctor,
                appointment_date=on_date,
                start_time=start_time,
                end_time=free_slots[start_time],
                booked_by=booked_by,
                reason=reason,
            )
            notify_patient(
                patient,
                f"Appointment {appointment.reference} confirmed with {doctor.display_name} "
                f"on {on_date:%d %b %Y} at {start_time:%H:%M}.",
            )
            return appointment
    except IntegrityError:
        raise BookingError(
            "This booking conflicts with another appointment. Please refresh and try again."
        )