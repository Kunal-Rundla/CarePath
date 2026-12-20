from functools import wraps

from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden


def receptionist_required(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if request.user.role != "RECEPTIONIST":
            return HttpResponseForbidden("You are not authorized to access this page.")
        return view_func(request, *args, **kwargs)

    return login_required(login_url="/accounts/login/")(wrapper)