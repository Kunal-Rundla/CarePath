from .models import Visit

LAB_PENDING_STATUSES = ("ORDERED", "SAMPLE_COLLECTED", "PROCESSING")


def close_visit_if_finished(visit):
    """Mark the visit Completed when nothing is left to do. Returns True if it was closed."""
    if visit.status != Visit.Status.OPEN:
        return False
    if visit.queue_status != Visit.QueueStatus.DONE:
        return False

    consultation = getattr(visit, "consultation", None)
    if consultation is not None and consultation.review_after_lab:
        return False

    if visit.lab_orders.filter(status__in=LAB_PENDING_STATUSES).exists():
        return False

    prescription = getattr(visit, "prescription", None)
    if prescription is not None and prescription.status != "DISPENSED":
        return False

    visit.status = Visit.Status.COMPLETED
    visit.save(update_fields=["status", "updated_at"])
    return True