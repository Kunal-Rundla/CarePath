from django.db import transaction

from notifications.services import notify_patient
from visits.closing import close_visit_if_finished
from visits.models import Visit
from visits.queue import requeue_for_review

from .models import LabOrder

from django.utils import timezone

LAB_LOCATION = "Laboratory"  # change to e.g. "Laboratory, Ground Floor, Wing C"

PENDING_STATUSES = (
    LabOrder.Status.ORDERED,
    LabOrder.Status.SAMPLE_COLLECTED,
    LabOrder.Status.PROCESSING,
)

NEXT_STATUS = {
    LabOrder.Status.ORDERED: LabOrder.Status.SAMPLE_COLLECTED,
    LabOrder.Status.SAMPLE_COLLECTED: LabOrder.Status.PROCESSING,
    LabOrder.Status.PROCESSING: LabOrder.Status.REPORT_READY,
}


class LabError(Exception):
    """Raised when a lab action is not allowed. Message is safe to show to staff."""


def order_tests(visit, tests, ordered_by):
    created = []

    for test in tests:
        already_active = (
            LabOrder.objects.filter(visit=visit, test=test)
            .exclude(status=LabOrder.Status.CANCELLED)
            .exists()
        )
        if already_active:
            continue
        created.append(LabOrder.objects.create(visit=visit, test=test, ordered_by=ordered_by))

    if created:
        names = ", ".join(order.test.name for order in created)
        notify_patient(
            visit.patient,
            f"{visit.doctor.display_name} ordered lab tests: {names}. "
            f"Please go to the {LAB_LOCATION} for sample collection.",
        )
    return created


def cancel_order(order):
    with transaction.atomic():
        order = LabOrder.objects.select_for_update().select_related("visit").get(pk=order.pk)

        if order.status != LabOrder.Status.ORDERED:
            raise LabError("Only tests that the lab has not started yet can be cancelled.")

        order.status = LabOrder.Status.CANCELLED
        order.save(update_fields=["status", "updated_at"])
        _after_change(order.visit)
    return order


def set_order_status(order, new_status, report_file=None):
    with transaction.atomic():
        order = (
            LabOrder.objects.select_for_update()
            .select_related("visit__patient", "test")
            .get(pk=order.pk)
        )

        if NEXT_STATUS.get(order.status) != new_status:
            raise LabError(
                f"A test that is '{order.get_status_display()}' cannot be moved to '{new_status}'."
            )

        update_fields = ["status", "updated_at"]

        if new_status == LabOrder.Status.REPORT_READY:
            if report_file is None:
                raise LabError("Please upload the report file before marking the test as ready.")
            order.report_file = report_file
            order.report_uploaded_at = timezone.now()
            update_fields += ["report_file", "report_uploaded_at"]

        order.status = new_status
        order.save(update_fields=update_fields)

        if new_status == LabOrder.Status.REPORT_READY:
            notify_patient(order.visit.patient, f"Your {order.test.name} report is ready.")

        _after_change(order.visit)
    return order


def _after_change(visit):
    visit = Visit.objects.select_for_update().get(pk=visit.pk)

    if visit.status != Visit.Status.OPEN or visit.queue_status != Visit.QueueStatus.DONE:
        return

    active_orders = visit.lab_orders.exclude(status=LabOrder.Status.CANCELLED)
    if active_orders.filter(status__in=PENDING_STATUSES).exists():
        return

    consultation = getattr(visit, "consultation", None)
    if consultation is not None and consultation.review_after_lab:
        if active_orders.exists():
            requeue_for_review(visit)
            return
        consultation.review_after_lab = False
        consultation.save(update_fields=["review_after_lab", "updated_at"])

    close_visit_if_finished(visit)