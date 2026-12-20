import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render

from patients.forms import ReceptionPatientForm
from patients.models import Patient
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST

from hospital.models import Doctor, DoctorLeave

from visits.models import Visit
from visits.services import CheckInError, check_in_appointment, create_walk_in_visit

from datetime import date, time, timedelta
from appointments.models import Appointment
from appointments.services import BookingError, book_appointment
from appointments.slots import get_available_slots
from .decorators import receptionist_required
from patients.matching import find_possible_duplicates

from notifications.services import notify_patient

import io

import qrcode
from django.http import HttpResponse
from qrcode.image.svg import SvgPathImage

from visits.qr import make_checkin_code

@login_required(login_url="/accounts/login/")
def dashboard(request):

    if request.user.role != "RECEPTIONIST":
        return HttpResponseForbidden(
            "You are not authorized to access this page."
        )

    return render(request, "reception/dashboard.html")


@login_required(login_url="/accounts/login/")
def register_patient(request):
    if request.user.role != "RECEPTIONIST":
        return HttpResponseForbidden(
            "You are not authorized to access this page."
        )

    duplicates = []

    if request.method == "POST":
        form = ReceptionPatientForm(request.POST)

        if form.is_valid():
            duplicates = find_possible_duplicates(form.cleaned_data)

            confirmed = request.POST.get("confirm_new") == "1"

            if not duplicates or confirmed:
                patient = form.save(commit=False)

                patient.registration_source = Patient.RegistrationSource.RECEPTION
                patient.registered_by = request.user
                patient.save()

                messages.success(
                    request,
                    f"Patient registered successfully. Patient ID: {patient.patient_id}",
                )

                return redirect("/reception/register/")

    else:
        form = ReceptionPatientForm()

    return render(
        request,
        "reception/register_patient.html",
        {
            "form": form,
            "duplicates": duplicates,
        }
    )

@login_required(login_url="/accounts/login/")
def patient_search(request):

    if request.user.role != "RECEPTIONIST":
        return HttpResponseForbidden(
            "You are not authorized to access this page."
        )

    query = request.GET.get("q", "").strip()

    patients = Patient.objects.filter(is_active=True)

    if query:
        conditions = (
            Q(full_name__icontains=query) |
            Q(patient_id__icontains=query)
        )

        if re.fullmatch(r"[\d\s+\-]+", query):
            digits = re.sub(r"\D", "", query)

            if len(digits) == 12 and digits.startswith("91"):
                digits = digits[2:]

            if digits:
                conditions |= Q(phone_number__contains=digits)

        patients = patients.filter(conditions)

    patients = patients[:20]

    return render(
        request,
        "reception/patient_search.html",
        {
            "patients": patients,
            "query": query,
        }
    )

@login_required(login_url="/accounts/login/")
def doctors_today(request):
    if request.user.role != "RECEPTIONIST":
        return HttpResponseForbidden("You are not authorized to access this page.")

    today = timezone.localdate()
    doctors = (
        Doctor.objects.filter(is_active=True)
        .select_related("user", "department")
        .prefetch_related("schedules", "leaves")
    )

    rows = []
    for doctor in doctors:
        on_leave = any(leave.date == today for leave in doctor.leaves.all())
        sessions = [
            s for s in doctor.schedules.all()
            if s.is_active and s.weekday == today.weekday()
        ]
        if on_leave:
            doctor.current_status = "NOT_IN_TODAY"
        rows.append({"doctor": doctor, "on_leave": on_leave, "sessions": sessions})

    # Doctors working today first
    rows.sort(key=lambda row: row["on_leave"] or not row["sessions"])

    return render(
        request,
        "reception/doctors_today.html",
        {
            "rows": rows,
            "today": today,
            "status_choices": Doctor.AvailabilityStatus.choices,
        },
    )


@login_required(login_url="/accounts/login/")
@require_POST
def update_doctor_status(request, doctor_id):
    if request.user.role != "RECEPTIONIST":
        return HttpResponseForbidden("You are not authorized to access this page.")

    doctor = get_object_or_404(Doctor, pk=doctor_id, is_active=True)
    new_status = request.POST.get("status")
    valid_statuses = {value for value, label in Doctor.AvailabilityStatus.choices}

    if new_status in valid_statuses:
        doctor.current_status = new_status
        doctor.save(update_fields=["current_status"])
        messages.success(
            request,
            f"{doctor} is now: {doctor.get_current_status_display()}.",
        )
    else:
        messages.error(request, "Invalid status.")

    return redirect("/reception/doctors/")

@login_required(login_url="/accounts/login/")
def appointment_booking(request, patient_pk):
    if request.user.role != "RECEPTIONIST":
        return HttpResponseForbidden("You are not authorized to access this page.")

    patient = get_object_or_404(Patient, pk=patient_pk, is_active=True)
    today = timezone.localdate()

    doctors = (
        Doctor.objects.filter(is_active=True)
        .select_related("user", "department")
        .order_by("department__name", "user__first_name")
    )

    doctor_text = request.GET.get("doctor", "")
    date_text = request.GET.get("date", "")

    selected_doctor = None
    if doctor_text.isdigit():
        selected_doctor = doctors.filter(pk=int(doctor_text)).first()

    selected_date = None
    if date_text:
        try:
            selected_date = date.fromisoformat(date_text)
        except ValueError:
            selected_date = None

    slots = []
    if selected_doctor and selected_date:
        slots = get_available_slots(selected_doctor, selected_date)

    upcoming = patient.appointments.filter(
        appointment_date__gte=today,
        status=Appointment.Status.BOOKED,
    ).select_related("doctor__user", "doctor__department")

    return render(
        request,
        "reception/book_appointment.html",
        {
            "patient": patient,
            "doctors": doctors,
            "selected_doctor": selected_doctor,
            "selected_date": selected_date,
            "slots": slots,
            "date_value": selected_date.isoformat() if selected_date else today.isoformat(),
            "today_value": today.isoformat(),
            "upcoming": upcoming,
        },
    )


@login_required(login_url="/accounts/login/")
@require_POST
def create_appointment(request, patient_pk):
    if request.user.role != "RECEPTIONIST":
        return HttpResponseForbidden("You are not authorized to access this page.")

    patient = get_object_or_404(Patient, pk=patient_pk, is_active=True)

    try:
        doctor = Doctor.objects.get(pk=int(request.POST.get("doctor", "")), is_active=True)
        on_date = date.fromisoformat(request.POST.get("date", ""))
        start_time = time.fromisoformat(request.POST.get("start", ""))
    except (ValueError, Doctor.DoesNotExist):
        messages.error(request, "Invalid booking request. Please try again.")
        return redirect(f"/reception/book/{patient.pk}/")

    try:
        appointment = book_appointment(
            patient=patient,
            doctor=doctor,
            on_date=on_date,
            start_time=start_time,
            booked_by=request.user,
            reason=request.POST.get("reason", "").strip()[:200],
        )
    except BookingError as error:
        messages.error(request, str(error))
        return redirect(
            f"/reception/book/{patient.pk}/?doctor={doctor.pk}&date={on_date.isoformat()}"
        )

    messages.success(
        request,
        f"Appointment {appointment.reference} booked with {doctor} "
        f"on {on_date:%d %b %Y} at {start_time:%H:%M}.",
    )
    return redirect(f"/reception/book/{patient.pk}/")


@login_required(login_url="/accounts/login/")
@require_POST
def cancel_appointment(request, appointment_id):
    if request.user.role != "RECEPTIONIST":
        return HttpResponseForbidden("You are not authorized to access this page.")

    appointment = get_object_or_404(Appointment, pk=appointment_id)

    if appointment.status == Appointment.Status.BOOKED:
        appointment.status = Appointment.Status.CANCELLED
        appointment.save(update_fields=["status"])
        messages.success(request, f"Appointment {appointment.reference} cancelled.")
        notify_patient(
            appointment.patient,
            f"Your appointment {appointment.reference} on "
            f"{appointment.appointment_date:%d %b %Y} at {appointment.start_time:%H:%M} "
            "was cancelled by the reception.",
        )
    else:
        messages.error(request, "Only booked appointments can be cancelled.")

    return redirect(f"/reception/book/{appointment.patient_id}/")

@receptionist_required
def appointments_by_date(request):
    today = timezone.localdate()
    date_text = request.GET.get("date", "")

    try:
        selected_date = date.fromisoformat(date_text) if date_text else today
    except ValueError:
        selected_date = today

    appointments = list(
        Appointment.objects.filter(appointment_date=selected_date)
                .select_related("patient", "doctor__user", "doctor__department", "visit")
        .order_by(
            "doctor__department__name",
            "doctor__user__first_name",
            "doctor_id",
            "start_time",
        )
    )

    status_counts = {}
    for appointment in appointments:
        status_counts[appointment.status] = status_counts.get(appointment.status, 0) + 1

    counts = {
        "total": len(appointments),
        "booked": status_counts.get("BOOKED", 0),
        "checked_in": status_counts.get("CHECKED_IN", 0),
        "cancelled": status_counts.get("CANCELLED", 0),
        "no_show": status_counts.get("NO_SHOW", 0),
    }

    return render(
        request,
        "reception/appointments_by_date.html",
        {
            "appointments": appointments,
            "selected_date": selected_date,
            "is_today": selected_date == today,
            "previous_date": (selected_date - timedelta(days=1)).isoformat(),
            "next_date": (selected_date + timedelta(days=1)).isoformat(),
            "counts": counts,
        },
    )

@receptionist_required
@require_POST
def appointment_check_in(request, appointment_id):
    appointment = get_object_or_404(
        Appointment.objects.select_related("patient", "doctor"),
        pk=appointment_id,
    )

    try:
        visit = check_in_appointment(appointment, checked_in_by=request.user)
    except CheckInError as error:
        messages.error(request, str(error))
        return redirect(f"/reception/appointments/?date={appointment.appointment_date.isoformat()}")

    messages.success(
        request,
        f"Checked in. Visit {visit.visit_id}, token number {visit.token_number}.",
    )
    return redirect(f"/reception/visits/{visit.pk}/slip/")


@receptionist_required
def walk_in_visit(request, patient_pk):
    patient = get_object_or_404(Patient, pk=patient_pk, is_active=True)
    today = timezone.localdate()

    on_leave_ids = DoctorLeave.objects.filter(date=today).values_list("doctor_id", flat=True)
    doctors = (
        Doctor.objects.filter(is_active=True)
        .exclude(pk__in=on_leave_ids)
        .select_related("user", "department")
        .order_by("department__name", "user__first_name")
    )

    if request.method == "POST":
        doctor_text = request.POST.get("doctor", "")
        doctor = doctors.filter(pk=int(doctor_text)).first() if doctor_text.isdigit() else None

        if doctor is None:
            messages.error(request, "Please select a doctor.")
        else:
            try:
                visit = create_walk_in_visit(
                    patient=patient,
                    doctor=doctor,
                    checked_in_by=request.user,
                    reason=request.POST.get("reason", "").strip()[:200],
                )
            except CheckInError as error:
                messages.error(request, str(error))
            else:
                messages.success(
                    request,
                    f"Visit {visit.visit_id} created. Token number: {visit.token_number}.",
                )
                return redirect(f"/reception/visits/{visit.pk}/slip/")

        return redirect(f"/reception/walk-in/{patient.pk}/")

    return render(
        request,
        "reception/walk_in.html",
        {"patient": patient, "doctors": doctors},
    )


@receptionist_required
def visit_slip(request, visit_pk):
    visit = get_object_or_404(
        Visit.objects.select_related("patient", "doctor__user", "doctor__department"),
        pk=visit_pk,
    )

    patients_ahead = Visit.objects.filter(
        doctor=visit.doctor,
        visit_date=visit.visit_date,
        queue_status=Visit.QueueStatus.WAITING,
        queue_joined_at__lt=visit.queue_joined_at,
    ).count()

    return render(
        request,
        "reception/visit_slip.html",
        {"visit": visit, "patients_ahead": patients_ahead},
    )

def _checkin_url(request):
    base_url = request.build_absolute_uri("/patient/check-in/")
    return f"{base_url}?code={make_checkin_code()}"


@receptionist_required
def checkin_qr_page(request):
    return render(
        request,
        "reception/checkin_qr.html",
        {"checkin_url": _checkin_url(request), "today": timezone.localdate()},
    )


@receptionist_required
def checkin_qr_image(request):
    image = qrcode.make(_checkin_url(request), image_factory=SvgPathImage, box_size=12)
    buffer = io.BytesIO()
    image.save(buffer)
    return HttpResponse(buffer.getvalue(), content_type="image/svg+xml")