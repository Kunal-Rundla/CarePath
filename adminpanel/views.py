from datetime import date, timedelta

from django.db.models import Count, Q
from django.shortcuts import render
from django.utils import timezone

from appointments.models import Appointment
from hospital.models import Doctor
from lab.models import LabOrder
from patients.models import Patient
from pharmacy.models import Prescription
from visits.models import Visit

from .decorators import admin_required


@admin_required
def admin_dashboard(request):
    today = timezone.localdate()
    date_text = request.GET.get("date", "")
    try:
        selected_date = date.fromisoformat(date_text) if date_text else today
    except ValueError:
        selected_date = today

    # Patients
    patients_on_date = Patient.objects.filter(created_at__date=selected_date).aggregate(
        total=Count("id"),
        online=Count("id", filter=Q(registration_source="ONLINE")),
        reception=Count("id", filter=Q(registration_source="RECEPTION")),
    )
    total_patients = Patient.objects.filter(is_active=True).count()

    # Appointments
    appointment_counts = {
        row["status"]: row["n"]
        for row in Appointment.objects.filter(appointment_date=selected_date)
        .values("status")
        .annotate(n=Count("id"))
        .order_by()
    }
    appointments = {
        "total": sum(appointment_counts.values()),
        "booked": appointment_counts.get("BOOKED", 0),
        "checked_in": appointment_counts.get("CHECKED_IN", 0),
        "cancelled": appointment_counts.get("CANCELLED", 0),
        "no_show": appointment_counts.get("NO_SHOW", 0),
    }

    # Visits
    visits = Visit.objects.filter(visit_date=selected_date)
    visit_stats = visits.aggregate(
        total=Count("id"),
        from_appointment=Count("id", filter=Q(source="APPOINTMENT")),
        walk_in=Count("id", filter=Q(source="WALK_IN")),
        qr=Count("id", filter=Q(check_in_method="QR")),
        manual=Count("id", filter=Q(check_in_method="MANUAL")),
        completed=Count("id", filter=Q(status="COMPLETED")),
        still_open=Count("id", filter=Q(status="OPEN")),
        waiting=Count("id", filter=Q(status="OPEN", queue_status="WAITING")),
        with_doctor=Count("id", filter=Q(queue_status__in=["CALLED", "IN_CONSULTATION"])),
        skipped=Count("id", filter=Q(queue_status="SKIPPED")),
    )

    by_department = (
        visits.values("doctor__department__name")
        .annotate(total=Count("id"), completed=Count("id", filter=Q(status="COMPLETED")))
        .order_by("doctor__department__name")
    )

    by_doctor = (
        Doctor.objects.filter(is_active=True)
        .select_related("user", "department")
        .annotate(
            visits_count=Count("visits", filter=Q(visits__visit_date=selected_date)),
            done_count=Count(
                "visits",
                filter=Q(visits__visit_date=selected_date, visits__queue_status="DONE"),
            ),
            waiting_count=Count(
                "visits",
                filter=Q(
                    visits__visit_date=selected_date,
                    visits__status="OPEN",
                    visits__queue_status="WAITING",
                ),
            ),
        )
        .order_by("department__name", "user__first_name")
    )

    # Lab
    lab_counts = {
        row["status"]: row["n"]
        for row in LabOrder.objects.values("status").annotate(n=Count("id")).order_by()
    }
    lab = {
        "ordered": lab_counts.get("ORDERED", 0),
        "sample_collected": lab_counts.get("SAMPLE_COLLECTED", 0),
        "processing": lab_counts.get("PROCESSING", 0),
        "reports_on_date": LabOrder.objects.filter(report_uploaded_at__date=selected_date).count(),
    }

    # Pharmacy
    rx_counts = {
        row["status"]: row["n"]
        for row in Prescription.objects.filter(released_at__isnull=False)
        .values("status")
        .annotate(n=Count("id"))
        .order_by()
    }
    pharmacy = {
        "pending": rx_counts.get("PENDING", 0),
        "preparing": rx_counts.get("PREPARING", 0),
        "ready": rx_counts.get("READY", 0),
        "dispensed_on_date": Prescription.objects.filter(dispensed_at__date=selected_date).count(),
    }

    # Last 7 days
    start = selected_date - timedelta(days=6)
    per_day = dict(
        Visit.objects.filter(visit_date__range=(start, selected_date))
        .values_list("visit_date")
        .annotate(n=Count("id"))
        .order_by()
    )
    trend = [
        {"date": start + timedelta(days=offset), "count": per_day.get(start + timedelta(days=offset), 0)}
        for offset in range(7)
    ]
    max_count = max((row["count"] for row in trend), default=0) or 1

    return render(
        request,
        "adminpanel/dashboard.html",
        {
            "selected_date": selected_date,
            "is_today": selected_date == today,
            "previous_date": (selected_date - timedelta(days=1)).isoformat(),
            "next_date": (selected_date + timedelta(days=1)).isoformat(),
            "patients": patients_on_date,
            "total_patients": total_patients,
            "appointments": appointments,
            "visit_stats": visit_stats,
            "by_department": by_department,
            "by_doctor": by_doctor,
            "lab": lab,
            "pharmacy": pharmacy,
            "trend": trend,
            "max_count": max_count,
        },
    )
