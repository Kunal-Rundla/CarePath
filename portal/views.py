from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.utils import timezone

from appointments.models import Appointment
from patients.matching import find_possible_duplicates
from patients.models import Patient
from visits.models import Visit
from visits.queue import queue_position

from .decorators import patient_required
from .forms import PatientSignUpForm


from datetime import date, time, timedelta

from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from appointments.services import BookingError, book_appointment
from appointments.slots import get_available_slots
from hospital.models import Doctor

from notifications.models import Notification

from urllib.parse import quote

from visits.qr import is_valid_checkin_code
from visits.services import CheckInError, check_in_appointment

from consultations.models import Consultation

from pharmacy.models import Prescription

from lab.models import LabOrder

User = get_user_model()
MAX_BOOKING_DAYS_AHEAD = 30
MAX_UPCOMING_APPOINTMENTS = 5

def patient_signup(request):
    if request.user.is_authenticated:
        return redirect("/home/")

    form = PatientSignUpForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        if find_possible_duplicates(form.cleaned_data):
            form.add_error(
                None,
                "We may already have a record for you. "
                "Please visit the hospital reception so they can link your account.",
            )
        else:
            full_name = form.cleaned_data["full_name"]
            first_name, _, last_name = full_name.partition(" ")

            try:
                with transaction.atomic():
                    user = User.objects.create_user(
                        username=form.cleaned_data["username"],
                        password=form.cleaned_data["password1"],
                        role=User.Role.PATIENT,
                        first_name=first_name,
                        last_name=last_name,
                    )
                    patient = form.save(commit=False)
                    patient.user = user
                    patient.registration_source = Patient.RegistrationSource.ONLINE
                    patient.save()
            except IntegrityError:
                form.add_error("username", "This username is already taken.")
            else:
                login(request, user)
                messages.success(
                    request,
                    f"Welcome! You are registered. Your Patient ID is {patient.patient_id}.",
                )
                return redirect("/patient/")

    return render(request, "portal/signup.html", {"form": form})


@patient_required
def patient_dashboard(request):
    patient = request.patient
    today = timezone.localdate()

    open_visits = Visit.objects.filter(
        patient=patient,
        visit_date=today,
        status=Visit.Status.OPEN,
    ).select_related("doctor__user", "doctor__department").prefetch_related("lab_orders__test")

    current_visits = []
    for visit in open_visits:
        patients_ahead, wait_minutes = None, None
        if visit.queue_status == Visit.QueueStatus.WAITING:
            patients_ahead, wait_minutes = queue_position(visit)
        current_visits.append(
            {"visit": visit, "patients_ahead": patients_ahead, "wait_minutes": wait_minutes}
        )

    upcoming = Appointment.objects.filter(
        patient=patient,
        status=Appointment.Status.BOOKED,
        appointment_date__gte=today,
    ).select_related("doctor__user", "doctor__department")

    past_visits = (
        Visit.objects.filter(patient=patient)
        .exclude(status=Visit.Status.OPEN)
        .select_related("doctor__user", "doctor__department")
        .prefetch_related("lab_orders__test")
        .order_by("-visit_date", "-checked_in_at")[:5]
    )

    lab_orders = (
    LabOrder.objects.filter(visit__patient=patient)
    .exclude(status=LabOrder.Status.CANCELLED)
    .select_related("test", "visit__doctor__user")
    .order_by("-ordered_at")[:10]
)
    notifications = list(Notification.objects.filter(user=request.user)[:5])
    unread_count = Notification.objects.filter(user=request.user, is_read=False).count()

    follow_ups = []
    follow_up_rows = (
        Consultation.objects.filter(
            visit__patient=patient,
            follow_up_date__gte=today,
        )
        .select_related("visit__doctor__user", "visit__doctor__department")
        .order_by("follow_up_date")
    )
    for consultation in follow_up_rows:
        follow_ups.append(
            {
                "consultation": consultation,
                "days_left": (consultation.follow_up_date - today).days,
            }
        )

    return render(
        request,
        "portal/dashboard.html",
        {
            "patient": patient,
            "current_visits": current_visits,
            "upcoming": upcoming,
            "past_visits": past_visits,
            "notifications": notifications,
            "unread_count": unread_count,
             "follow_ups": follow_ups,
             "lab_orders": lab_orders,
        },
    )
@patient_required
def patient_booking(request):
    today = timezone.localdate()
    last_allowed_date = today + timedelta(days=MAX_BOOKING_DAYS_AHEAD)

    doctors = (
        Doctor.objects.filter(is_active=True, department__is_active=True)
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
    date_error = ""
    if selected_doctor and selected_date:
        if selected_date > last_allowed_date:
            date_error = f"You can book up to {MAX_BOOKING_DAYS_AHEAD} days ahead."
        else:
            slots = get_available_slots(selected_doctor, selected_date)

    return render(
        request,
        "portal/book_appointment.html",
        {
            "doctors": doctors,
            "selected_doctor": selected_doctor,
            "selected_date": selected_date,
            "slots": slots,
            "date_error": date_error,
            "date_value": selected_date.isoformat() if selected_date else today.isoformat(),
            "today_value": today.isoformat(),
            "max_value": last_allowed_date.isoformat(),
        },
    )


@patient_required
@require_POST
def patient_create_appointment(request):
    patient = request.patient
    today = timezone.localdate()

    try:
        doctor = Doctor.objects.get(
            pk=int(request.POST.get("doctor", "")),
            is_active=True,
            department__is_active=True,
        )
        on_date = date.fromisoformat(request.POST.get("date", ""))
        start_time = time.fromisoformat(request.POST.get("start", ""))
    except (ValueError, Doctor.DoesNotExist):
        messages.error(request, "Invalid booking request. Please try again.")
        return redirect("/patient/book/")

    if on_date > today + timedelta(days=MAX_BOOKING_DAYS_AHEAD):
        messages.error(request, f"You can book up to {MAX_BOOKING_DAYS_AHEAD} days ahead.")
        return redirect("/patient/book/")

    upcoming_count = Appointment.objects.filter(
        patient=patient,
        status=Appointment.Status.BOOKED,
        appointment_date__gte=today,
    ).count()
    if upcoming_count >= MAX_UPCOMING_APPOINTMENTS:
        messages.error(
            request,
            f"You already have {MAX_UPCOMING_APPOINTMENTS} upcoming appointments. "
            "Please cancel one before booking another.",
        )
        return redirect("/patient/")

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
        return redirect(f"/patient/book/?doctor={doctor.pk}&date={on_date.isoformat()}")

    messages.success(
        request,
        f"Appointment {appointment.reference} booked with {doctor} "
        f"on {on_date:%d %b %Y} at {start_time:%H:%M}.",
    )
    return redirect("/patient/")


@patient_required
@require_POST
def patient_cancel_appointment(request, appointment_id):
    appointment = get_object_or_404(Appointment, pk=appointment_id, patient=request.patient)

    if appointment.status == Appointment.Status.BOOKED:
        appointment.status = Appointment.Status.CANCELLED
        appointment.save(update_fields=["status"])
        messages.success(request, f"Appointment {appointment.reference} cancelled.")
    else:
        messages.error(request, "Only booked appointments can be cancelled.")

    return redirect("/patient/")

@patient_required
def patient_check_in(request):
    today = timezone.localdate()

    if request.method == "POST":
        code = request.POST.get("code", "")
    else:
        code = request.GET.get("code", "")
    code_ok = is_valid_checkin_code(code)

    if request.method == "POST":
        appointment_text = request.POST.get("appointment_id", "")

        if not code_ok:
            messages.error(
                request,
                "This QR code is not valid for today. "
                "Please scan the QR code at the hospital entrance.",
            )
        elif not appointment_text.isdigit():
            messages.error(request, "Invalid request.")
        else:
            appointment = get_object_or_404(
                Appointment,
                pk=int(appointment_text),
                patient=request.patient,
            )
            try:
                visit = check_in_appointment(
                    appointment,
                    checked_in_by=request.user,
                    method=Visit.CheckInMethod.QR,
                )
            except CheckInError as error:
                messages.error(request, str(error))
            else:
                messages.success(request, f"Checked in! Your token number is {visit.token_number}.")
                return redirect("/patient/")

        return redirect(f"/patient/check-in/?code={quote(code)}")

    appointments = []
    if code_ok:
        appointments = Appointment.objects.filter(
            patient=request.patient,
            appointment_date=today,
            status=Appointment.Status.BOOKED,
        ).select_related("doctor__user", "doctor__department")

    return render(
        request,
        "portal/check_in.html",
        {"code": code, "code_ok": code_ok, "appointments": appointments},
    )
@patient_required
def patient_prescription(request, visit_pk):
    prescription = get_object_or_404(
        Prescription.objects.select_related(
            "visit__doctor__user", "visit__doctor__department"
        ).prefetch_related("items"),
        visit__pk=visit_pk,
        visit__patient=request.patient,
        released_at__isnull=False,
    )
    return render(request, "portal/prescription.html", {"prescription": prescription})