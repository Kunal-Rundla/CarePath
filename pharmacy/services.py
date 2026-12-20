from django.db import transaction
from django.utils import timezone

from notifications.services import notify_patient
from visits.closing import close_visit_if_finished
from visits.models import Visit

from .models import Prescription

PHARMACY_LOCATION = "Pharmacy"  # change to e.g. "Pharmacy, Ground Floor, near main entrance"

NEXT_STATUS = {
    Prescription.Status.PENDING: Prescription.Status.PREPARING,
    Prescription.Status.PREPARING: Prescription.Status.READY,
    Prescription.Status.READY: Prescription.Status.DISPENSED,
}


class PharmacyError(Exception):
    """Raised when a pharmacy action is not allowed. Message is safe to show to staff."""


def set_prescription_status(prescription, new_status, changed_by):
    with transaction.atomic():
        prescription = (
            Prescription.objects.select_for_update()
            .select_related("visit__patient")
            .get(pk=prescription.pk)
        )

        if prescription.released_at is None:
            raise PharmacyError("The doctor has not released this prescription yet.")

        if NEXT_STATUS.get(prescription.status) != new_status:
            raise PharmacyError(
                f"A prescription that is '{prescription.get_status_display()}' "
                f"cannot be moved to '{new_status}'."
            )

        prescription.status = new_status
        update_fields = ["status", "updated_at"]

        if new_status == Prescription.Status.DISPENSED:
            prescription.dispensed_at = timezone.now()
            prescription.dispensed_by = changed_by
            update_fields += ["dispensed_at", "dispensed_by"]

        prescription.save(update_fields=update_fields)

        patient = prescription.visit.patient

        if new_status == Prescription.Status.READY:
            notify_patient(
                patient,
                f"Your medicines are ready for pickup. Please collect them from the {PHARMACY_LOCATION}.",
            )

        if new_status == Prescription.Status.DISPENSED:
            visit = Visit.objects.select_for_update().get(pk=prescription.visit_id)
            close_visit_if_finished(visit)

    return prescription