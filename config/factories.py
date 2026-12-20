import itertools
from datetime import date, time, timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from hospital.models import Department, Doctor, DoctorSchedule
from patients.models import Patient

User = get_user_model()

PASSWORD = "Test#Pass12345"

_phone_numbers = itertools.count(9000000100)


def make_user(username, role, **extra):
    return User.objects.create_user(username=username, password=PASSWORD, role=role, **extra)


def make_patient(name="Test Patient", with_login=False, **extra):
    phone = extra.pop("phone_number", str(next(_phone_numbers)))
    user = make_user(f"patient{phone}", "PATIENT") if with_login else None

    fields = {
        "full_name": name,
        "date_of_birth": date(1990, 1, 1),
        "gender": Patient.Gender.MALE,
        "phone_number": phone,
        "registration_source": Patient.RegistrationSource.RECEPTION,
        "user": user,
    }
    fields.update(extra)
    return Patient.objects.create(**fields)


def make_department(name="General Medicine"):
    department, _ = Department.objects.get_or_create(
        name=name, defaults={"location": "Floor 1, Wing A"}
    )
    return department


def make_doctor(username="dr_test", department=None, first_name="Test", last_name="Doctor"):
    user = make_user(username, "DOCTOR", first_name=first_name, last_name=last_name)
    return Doctor.objects.create(
        user=user,
        department=department or make_department(),
        specialization="General",
        qualification="MBBS",
        room_number="12",
    )


def add_schedule(doctor, on_date, start=time(10, 0), end=time(11, 0), slot_minutes=15):
    return DoctorSchedule.objects.create(
        doctor=doctor,
        weekday=on_date.weekday(),
        start_time=start,
        end_time=end,
        slot_minutes=slot_minutes,
    )


def future_date(days=3):
    return timezone.localdate() + timedelta(days=days)