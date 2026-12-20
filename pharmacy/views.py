from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .decorators import pharmacist_required
from .models import Prescription
from .services import PharmacyError, set_prescription_status


@pharmacist_required
def pharmacy_dashboard(request):
    related = ("visit__patient", "visit__doctor__user")

    active = list(
        Prescription.objects.filter(
            released_at__isnull=False,
            status__in=[
                Prescription.Status.PENDING,
                Prescription.Status.PREPARING,
                Prescription.Status.READY,
            ],
        )
        .select_related(*related)
        .prefetch_related("items")
        .order_by("released_at")
    )

    dispensed = (
        Prescription.objects.filter(status=Prescription.Status.DISPENSED)
        .select_related(*related)
        .prefetch_related("items")
        .order_by("-dispensed_at")[:15]
    )

    counts = {
        "pending": sum(1 for p in active if p.status == Prescription.Status.PENDING),
        "preparing": sum(1 for p in active if p.status == Prescription.Status.PREPARING),
        "ready": sum(1 for p in active if p.status == Prescription.Status.READY),
    }

    return render(
        request,
        "pharmacy/dashboard.html",
        {"active": active, "dispensed": dispensed, "counts": counts},
    )


@pharmacist_required
@require_POST
def update_status(request, prescription_pk):
    prescription = get_object_or_404(Prescription, pk=prescription_pk)
    new_status = request.POST.get("status", "")
    allowed = (
        Prescription.Status.PREPARING,
        Prescription.Status.READY,
        Prescription.Status.DISPENSED,
    )

    if new_status not in allowed:
        messages.error(request, "Invalid status.")
    else:
        try:
            prescription = set_prescription_status(prescription, new_status, request.user)
        except PharmacyError as error:
            messages.error(request, str(error))
        else:
            messages.success(
                request,
                f"{prescription.visit.visit_id}: {prescription.get_status_display()}.",
            )

    return redirect("/pharmacy/")