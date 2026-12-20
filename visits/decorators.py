from functools import wraps

from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden


def doctor_required(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if request.user.role != "DOCTOR":
            return HttpResponseForbidden("You are not authorized to access this page.")

        doctor = getattr(request.user, "doctor_profile", None)
        if doctor is None or not doctor.is_active:
            return HttpResponseForbidden("No active doctor profile is linked to this account.")

        request.doctor = doctor
        return view_func(request, *args, **kwargs)

    return login_required(login_url="/accounts/login/")(wrapper)