from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import redirect


@login_required(login_url="/accounts/login/")
def role_redirect(request):
    role = request.user.role

    if role == "RECEPTIONIST":
        return redirect("/reception/")
    if role == "DOCTOR":
        return redirect("/doctor/")
    if role == "PATIENT":
        return redirect("/patient/")
    if role == "LAB_STAFF":
        return redirect("/lab/")
    if role == "PHARMACIST":
        return redirect("/pharmacy/")
    if role == "ADMIN":
        return redirect("/hospital-admin/")

    return HttpResponseForbidden("No dashboard is available for your role yet.")