from django.db import transaction
from django.utils import timezone

from hospital.models import Doctor
from notifications.services import notify_patient

from .models import Visit
from .closing import close_visit_if_finished

ACTIVE_QUEUE_STATUSES = (Visit.QueueStatus.CALLED, Visit.QueueStatus.IN_CONSULTATION)
NEAR_TURN_PATIENTS = 2
DEFAULT_CONSULTATION_MINUTES = 10


class QueueError(Exception):
    """Raised when a queue action is not allowed. Message is safe to show to the doctor."""


def _set_doctor_status(doctor, status):
    doctor.current_status = status
    doctor.save(update_fields=["current_status"])


def _lock(visit):
    doctor = Doctor.objects.select_for_update().get(pk=visit.doctor_id)
    visit = Visit.objects.select_for_update().get(pk=visit.pk)
    if visit.visit_date != timezone.localdate():
        raise QueueError("This visit is not from today.")
    return doctor, visit


def _someone_is_active(doctor, visit_date):
    return Visit.objects.filter(
        doctor=doctor,
        visit_date=visit_date,
        queue_status__in=ACTIVE_QUEUE_STATUSES,
    ).exists()


def _notify_called(visit, doctor):
    notify_patient(
        visit.patient,
        f"It is your turn (token {visit.token_number}). Please go to {doctor.location_text}.",
    )


def _notify_near_turn(doctor, on_date):
    """Tell waiting patients, once, when only a few patients are ahead of them."""
    someone_with_doctor = _someone_is_active(doctor, on_date)

    waiting_visits = (
        Visit.objects.filter(
            doctor=doctor,
            visit_date=on_date,
            status=Visit.Status.OPEN,
            queue_status=Visit.QueueStatus.WAITING,
        )
        .select_related("patient")
        .order_by("queue_joined_at", "token_number")
    )

    for position, visit in enumerate(waiting_visits):
        patients_ahead = position + (1 if someone_with_doctor else 0)
        if patients_ahead > NEAR_TURN_PATIENTS:
            break

        if not visit.near_turn_notified:
            visit.near_turn_notified = True
            visit.save(update_fields=["near_turn_notified", "updated_at"])
            notify_patient(
                visit.patient,
                f"Your turn is near. Patients ahead of you: {patients_ahead}. "
                f"Please be ready near {doctor.location_text}.",
            )


def call_next(doctor):
    today = timezone.localdate()

    with transaction.atomic():
        doctor = Doctor.objects.select_for_update().get(pk=doctor.pk)

        if _someone_is_active(doctor, today):
            raise QueueError("Complete or skip the current patient before calling the next one.")

        visit = (
            Visit.objects.filter(
                doctor=doctor,
                visit_date=today,
                status=Visit.Status.OPEN,
                queue_status=Visit.QueueStatus.WAITING,
            )
            .order_by("queue_joined_at", "token_number")
            .first()
        )
        if visit is None:
            raise QueueError("No patients are waiting.")

        visit.queue_status = Visit.QueueStatus.CALLED
        visit.save(update_fields=["queue_status", "updated_at"])
        _set_doctor_status(doctor, Doctor.AvailabilityStatus.IN_CONSULTATION)

        _notify_called(visit, doctor)
        _notify_near_turn(doctor, today)
        return visit


def skip_visit(visit):
    with transaction.atomic():
        doctor, visit = _lock(visit)

        if visit.queue_status != Visit.QueueStatus.CALLED:
            raise QueueError("Only the called patient can be skipped.")

        visit.queue_status = Visit.QueueStatus.SKIPPED
        visit.save(update_fields=["queue_status", "updated_at"])
        _set_doctor_status(doctor, Doctor.AvailabilityStatus.AVAILABLE)

        notify_patient(
            visit.patient,
            f"You were not present when token {visit.token_number} was called. "
            "Please contact the reception.",
        )
        _notify_near_turn(doctor, visit.visit_date)
        return visit


def recall_visit(visit):
    with transaction.atomic():
        doctor, visit = _lock(visit)

        if visit.queue_status != Visit.QueueStatus.SKIPPED:
            raise QueueError("Only a skipped patient can be recalled.")
        if _someone_is_active(doctor, visit.visit_date):
            raise QueueError("Complete or skip the current patient before recalling another one.")

        visit.queue_status = Visit.QueueStatus.CALLED
        visit.save(update_fields=["queue_status", "updated_at"])
        _set_doctor_status(doctor, Doctor.AvailabilityStatus.IN_CONSULTATION)

        _notify_called(visit, doctor)
        return visit


def complete_visit(visit):
    with transaction.atomic():
        doctor, visit = _lock(visit)

        if visit.queue_status not in ACTIVE_QUEUE_STATUSES:
            raise QueueError("Only the called patient can be completed.")

        visit.queue_status = Visit.QueueStatus.DONE
        visit.save(update_fields=["queue_status", "updated_at"])
        _set_doctor_status(doctor, Doctor.AvailabilityStatus.AVAILABLE)

        prescription = getattr(visit, "prescription", None)
        if prescription is not None and prescription.released_at is None:
            prescription.released_at = timezone.now()
            prescription.save(update_fields=["released_at", "updated_at"])

        close_visit_if_finished(visit)
        _notify_near_turn(doctor, visit.visit_date)
        return visit


def consultation_minutes(doctor, on_date):
    schedule = doctor.schedules.filter(is_active=True, weekday=on_date.weekday()).first()
    return schedule.slot_minutes if schedule else DEFAULT_CONSULTATION_MINUTES


def queue_position(visit):
    """For a waiting visit: return (patients_ahead, estimated_wait_in_minutes)."""
    waiting_ahead = Visit.objects.filter(
        doctor=visit.doctor,
        visit_date=visit.visit_date,
        status=Visit.Status.OPEN,
        queue_status=Visit.QueueStatus.WAITING,
        queue_joined_at__lt=visit.queue_joined_at,
    ).count()

    someone_with_doctor = _someone_is_active(visit.doctor, visit.visit_date)
    patients_ahead = waiting_ahead + (1 if someone_with_doctor else 0)

    minutes = patients_ahead * consultation_minutes(visit.doctor, visit.visit_date)
    return patients_ahead, minutes

def requeue_for_review(visit):
    """All lab reports are ready: send the patient back to the doctor's queue (same visit)."""
    today = timezone.localdate()
    consultation = visit.consultation

    with transaction.atomic():
        consultation.review_after_lab = False
        consultation.save(update_fields=["review_after_lab", "updated_at"])

        if visit.visit_date != today:
            notify_patient(
                visit.patient,
                "All your lab reports are ready. Please book a follow-up appointment with "
                f"{visit.doctor.display_name} to discuss them.",
            )
            close_visit_if_finished(visit)
            return False

        doctor = Doctor.objects.select_for_update().get(pk=visit.doctor_id)
        visit.queue_status = Visit.QueueStatus.WAITING
        visit.queue_joined_at = timezone.now()
        visit.near_turn_notified = False
        visit.save(
            update_fields=["queue_status", "queue_joined_at", "near_turn_notified", "updated_at"]
        )

        notify_patient(
            visit.patient,
            f"All your lab reports are ready. Please wait for {doctor.display_name} "
            f"to review them (token {visit.token_number}).",
        )
        _notify_near_turn(doctor, today)
        return True

def send_back_for_review(visit):
    """Send a patient back to the doctor's queue after all lab reports are ready."""
    with transaction.atomic():
        doctor, visit = _lock(visit)

        if visit.status != Visit.Status.OPEN or visit.queue_status != Visit.QueueStatus.DONE:
            raise QueueError("This patient is not waiting for a review.")

        orders = visit.lab_orders.exclude(status="CANCELLED")

        if not orders.exists():
            raise QueueError("This visit has no lab tests.")

        if orders.exclude(status="REPORT_READY").exists():
            raise QueueError("Some lab reports are not ready yet.")

        requeue_for_review(visit)

    return visit