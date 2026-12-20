from datetime import datetime, timedelta

from django.utils import timezone

from hospital.models import DoctorLeave

from .models import ACTIVE_STATUSES, Appointment


def get_available_slots(doctor, on_date):
    """Return a sorted list of (start_time, end_time) free slots for a doctor on a date."""
    today = timezone.localdate()

    if not doctor.is_active or on_date < today:
        return []

    if DoctorLeave.objects.filter(doctor=doctor, date=on_date).exists():
        return []

    booked_starts = set(
        Appointment.objects.filter(
            doctor=doctor,
            appointment_date=on_date,
            status__in=ACTIVE_STATUSES,
        ).values_list("start_time", flat=True)
    )

    now_time = timezone.localtime().time()
    slots = []

    sessions = doctor.schedules.filter(is_active=True, weekday=on_date.weekday())
    for session in sessions:
        step = timedelta(minutes=session.slot_minutes)
        current = datetime.combine(on_date, session.start_time)
        session_end = datetime.combine(on_date, session.end_time)

        while current + step <= session_end:
            start = current.time()
            already_passed = on_date == today and start <= now_time
            if start not in booked_starts and not already_passed:
                slots.append((start, (current + step).time()))
            current += step

    return sorted(slots)