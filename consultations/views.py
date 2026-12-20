from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from notifications.services import notify_patient
from pharmacy.forms import PrescriptionItemFormSet
from pharmacy.models import Prescription
from visits.decorators import doctor_required
from visits.models import Visit
from visits.queue import ACTIVE_QUEUE_STATUSES, QueueError, complete_visit

from .forms import ConsultationForm
from .models import Consultation
from django.views.decorators.http import require_POST

from lab.models import LabOrder
from lab.services import LabError, cancel_order, order_tests


def _save_prescription(prescription, formset):
    if prescription.pk is None:
        if not formset.has_changed():
            return
        prescription.save()

    formset.save()

    if not prescription.items.exists():
        prescription.delete()


@doctor_required
def consultation_detail(request, visit_pk):
    visit = get_object_or_404(
        Visit.objects.select_related("patient", "doctor__user", "doctor__department"),
        pk=visit_pk,
        doctor=request.doctor,
    )
    consultation = Consultation.objects.filter(visit=visit).first()
    prescription = Prescription.objects.filter(visit=visit).first()

    editable = (
        visit.visit_date == timezone.localdate()
        and visit.queue_status in ACTIVE_QUEUE_STATUSES
    )
    can_edit_prescription = editable and (
        prescription is None or prescription.status == Prescription.Status.PENDING
    )
    old_follow_up = consultation.follow_up_date if consultation else None
    prescription_object = prescription or Prescription(visit=visit)

    if request.method == "POST":
        if not editable:
            messages.error(request, "This consultation can no longer be edited.")
            return redirect(f"/doctor/consultation/{visit.pk}/")

        form = ConsultationForm(request.POST, instance=consultation, visit=visit)
        formset = None
        if can_edit_prescription:
            formset = PrescriptionItemFormSet(
                request.POST, instance=prescription_object, prefix="items"
            )
        completing = "complete" in request.POST

        form_ok = form.is_valid()
        formset_ok = formset.is_valid() if formset is not None else True

        if form_ok and formset_ok:
            if completing and not form.cleaned_data["diagnosis"].strip():
                form.add_error(
                    "diagnosis",
                    "Please enter a diagnosis before completing the consultation.",
                )
            else:
                with transaction.atomic():
                    saved = form.save(commit=False)
                    saved.visit = visit
                    saved.save()
                    if formset is not None:
                        _save_prescription(prescription_object, formset)
                    order_tests(visit, form.cleaned_data["lab_tests"], request.user)

                if saved.follow_up_date and saved.follow_up_date != old_follow_up:
                    notify_patient(
                        visit.patient,
                        f"{visit.doctor.display_name} advised a follow-up visit on "
                        f"{saved.follow_up_date:%d %b %Y}. You can book it from your dashboard.",
                    )

                if completing:
                    try:
                        complete_visit(visit)
                    except QueueError as error:
                        messages.error(request, str(error))
                        return redirect(f"/doctor/consultation/{visit.pk}/")
                    messages.success(
                        request,
                        f"Consultation completed for token {visit.token_number}.",
                    )
                    return redirect("/doctor/")

                messages.success(request, "Notes saved.")
                return redirect(f"/doctor/consultation/{visit.pk}/")
    else:
        form = ConsultationForm(instance=consultation, visit=visit)
        formset = None
        if can_edit_prescription:
            formset = PrescriptionItemFormSet(instance=prescription_object, prefix="items")

    history = (
        Consultation.objects.filter(visit__patient=visit.patient)
        .exclude(visit=visit)
        .select_related(
            "visit__doctor__user",
            "visit__doctor__department",
            "visit__prescription",
        )
        .prefetch_related("visit__prescription__items", "visit__lab_orders__test")
        .order_by("-visit__visit_date", "-visit__pk")[:10]
    )
    
    lab_orders = LabOrder.objects.filter(visit=visit).select_related("test")

    return render(
        request,
        "doctor/consultation.html",
        {
            "visit": visit,
            "patient": visit.patient,
            "consultation": consultation,
            "form": form,
            "formset": formset,
            "prescription": prescription,
            "prescription_items": prescription.items.all() if prescription else [],
            "editable": editable,
            "history": history,
            "lab_orders": lab_orders,
        },
    )

@doctor_required
@require_POST
def cancel_lab_order(request, visit_pk, order_pk):
    order = get_object_or_404(
        LabOrder.objects.select_related("visit", "test"),
        pk=order_pk,
        visit__pk=visit_pk,
        visit__doctor=request.doctor,
    )

    try:
        cancel_order(order)
    except LabError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"{order.test.name} cancelled.")

    return redirect(f"/doctor/consultation/{visit_pk}/")