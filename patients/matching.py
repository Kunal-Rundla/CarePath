from django.db.models import Q

from .models import Patient


def find_possible_duplicates(cleaned_data):
    name = cleaned_data["full_name"]
    phone = cleaned_data["phone_number"]

    conditions = Q(phone_number=phone, full_name__iexact=name)

    if not cleaned_data.get("dob_is_estimated"):
        dob = cleaned_data["date_of_birth"]
        conditions |= Q(full_name__iexact=name, date_of_birth=dob)
        conditions |= Q(phone_number=phone, date_of_birth=dob)

    return list(Patient.objects.filter(is_active=True).filter(conditions)[:5])