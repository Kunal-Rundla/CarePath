import mimetypes

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from .decorators import lab_staff_required
from .forms import ReportUploadForm
from .models import LabOrder
from .services import PENDING_STATUSES, LabError, set_order_status


@lab_staff_required
def lab_dashboard(request):
    related = ("test", "visit__patient", "visit__doctor__user")

    pending = (
        LabOrder.objects.filter(status__in=PENDING_STATUSES)
        .select_related(*related)
        .order_by("ordered_at")
    )
    recent_ready = (
        LabOrder.objects.filter(status=LabOrder.Status.REPORT_READY)
        .select_related(*related)
        .order_by("-updated_at")[:15]
    )

    return render(
        request,
        "lab/dashboard.html",
        {"pending": pending, "recent_ready": recent_ready},
    )


@lab_staff_required
@require_POST
def update_status(request, order_pk):
    order = get_object_or_404(LabOrder, pk=order_pk)
    new_status = request.POST.get("status", "")
    allowed = (LabOrder.Status.SAMPLE_COLLECTED, LabOrder.Status.PROCESSING)

    if new_status not in allowed:
        messages.error(request, "Invalid status. A report is marked ready by uploading the file.")
    else:
        try:
            order = set_order_status(order, new_status)
        except LabError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, f"{order.test.name}: {order.get_status_display()}.")

    return redirect("/lab/")


@lab_staff_required
@require_POST
def upload_report(request, order_pk):
    order = get_object_or_404(LabOrder, pk=order_pk)
    form = ReportUploadForm(request.POST, request.FILES)

    if not form.is_valid():
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
        return redirect("/lab/")

    try:
        order = set_order_status(
            order,
            LabOrder.Status.REPORT_READY,
            report_file=form.cleaned_data["report_file"],
        )
    except LabError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Report uploaded. {order.test.name} is ready.")

    return redirect("/lab/")


@login_required(login_url="/accounts/login/")
def report_download(request, order_pk):
    order = get_object_or_404(
        LabOrder.objects.select_related("test", "visit__patient", "visit__doctor"),
        pk=order_pk,
    )

    if order.status != LabOrder.Status.REPORT_READY or not order.report_file:
        raise Http404

    role = request.user.role
    allowed = (
        role == "LAB_STAFF"
        or (role == "PATIENT" and order.visit.patient.user_id == request.user.id)
        or (role == "DOCTOR" and order.visit.doctor.user_id == request.user.id)
    )
    if not allowed:
        raise Http404

    extension = order.report_file.name.rsplit(".", 1)[-1].lower()
    filename = f"{order.visit.visit_id}-{slugify(order.test.name)}.{extension}"
    content_type = mimetypes.guess_type(order.report_file.name)[0] or "application/octet-stream"

    response = FileResponse(
        order.report_file.open("rb"),
        content_type=content_type,
        filename=filename,
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response
