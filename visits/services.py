from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from appointments.models import Appointment
from hospital.models import Doctor, DoctorLeave

from .models import Visit
from notifications.services import notify_patient
from datetime import datetime, timedelta


QR_CHECK_IN_OPENS_MINUTES_BEFORE = 60

class CheckInError(Exception):
    """Raised when a check-in or walk-in visit is not allowed. Message is safe to show to staff."""


def _issue_visit(*, patient, doctor, source, method, checked_in_by, appointment=None, reason=""):
    today = timezone.localdate()

    already_open = Visit.objects.filter(
        patient=patient,
        doctor=doctor,
        visit_date=today,
        status=Visit.Status.OPEN,
    ).exists()
    if already_open:
        raise CheckInError("This patient already has an open visit with this doctor today.")

    for _attempt in range(3):
        try:
            with transaction.atomic():
                Doctor.objects.select_for_update().get(pk=doctor.pk)

                if appointment is not None:
                    appointment = Appointment.objects.select_for_update().get(pk=appointment.pk)
                    if appointment.status != Appointment.Status.BOOKED:
                        raise CheckInError(
                            "This appointment is already checked in or is no longer active."
                        )

                highest_token = Visit.objects.filter(
                    doctor=doctor, visit_date=today
                ).aggregate(highest=Max("token_number"))["highest"]

                visit = Visit.objects.create(
                    patient=patient,
                    doctor=doctor,
                    appointment=appointment,
                    source=source,
                    visit_date=today,
                    token_number=(highest_token or 0) + 1,
                    reason=reason,
                    check_in_method=method,
                    checked_in_by=checked_in_by,
                )
                notify_patient(
                    patient,
                    f"Checked in. Your token number is {visit.token_number} with "
                    f"{doctor.display_name}. Please go to {doctor.location_text}.",
                )

                if appointment is not None:
                    appointment.status = Appointment.Status.CHECKED_IN
                    appointment.save(update_fields=["status"])

            return visit
        except IntegrityError:
            continue

    raise CheckInError("Could not issue a token right now. Please try again.")


def check_in_appointment(appointment, *, checked_in_by, method=Visit.CheckInMethod.MANUAL):
    if appointment.status == Appointment.Status.CHECKED_IN:
        raise CheckInError("This appointment is already checked in.")
    if appointment.status != Appointment.Status.BOOKED:
        raise CheckInError("Only booked appointments can be checked in.")
    if appointment.appointment_date != timezone.localdate():
        raise CheckInError("This appointment is not for today.")
    if method == Visit.CheckInMethod.QR:
        opens_at = datetime.combine(
            appointment.appointment_date, appointment.start_time
        ) - timedelta(minutes=QR_CHECK_IN_OPENS_MINUTES_BEFORE)
        now = timezone.localtime().replace(tzinfo=None)
        if now < opens_at:
            raise CheckInError(
                f"Check-in opens at {opens_at:%H:%M}. "
                "Please come back then, or check in at the reception."
            )
    if not appointment.patient.is_active or not appointment.doctor.is_active:
        raise CheckInError("The patient or the doctor is not active.")

    return _issue_visit(
        patient=appointment.patient,
        doctor=appointment.doctor,
        source=Visit.Source.APPOINTMENT,
        method=method,
        checked_in_by=checked_in_by,
        appointment=appointment,
        reason=appointment.reason,
    )


def create_walk_in_visit(*, patient, doctor, checked_in_by, reason=""):
    today = timezone.localdate()

    if not patient.is_active or not doctor.is_active:
        raise CheckInError("The patient or the doctor is not active.")
    if DoctorLeave.objects.filter(doctor=doctor, date=today).exists():
        raise CheckInError("This doctor is on leave today.")
    if Appointment.objects.filter(
        patient=patient,
        doctor=doctor,
        appointment_date=today,
        status=Appointment.Status.BOOKED,
    ).exists():
        raise CheckInError(
            "This patient has an appointment with this doctor today. Please use Check-in instead."
        )

    return _issue_visit(
        patient=patient,
        doctor=doctor,
        source=Visit.Source.WALK_IN,
        method=Visit.CheckInMethod.MANUAL,
        checked_in_by=checked_in_by,
        reason=reason,
    )