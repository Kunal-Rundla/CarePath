from functools import wraps

from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden


def patient_required(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if request.user.role != "PATIENT":
            return HttpResponseForbidden("You are not authorized to access this page.")

        patient = getattr(request.user, "patient_profile", None)
        if patient is None or not patient.is_active:
            return HttpResponseForbidden(
                "No patient profile is linked to this account. Please contact the reception."
            )

        request.patient = patient
        return view_func(request, *args, **kwargs)

    return login_required(login_url="/accounts/login/")(wrapper)