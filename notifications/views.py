from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .models import Notification


@login_required(login_url="/accounts/login/")
def notification_list(request):
    notifications = Notification.objects.filter(user=request.user)[:50]
    return render(request, "notifications/list.html", {"notifications": notifications})


@login_required(login_url="/accounts/login/")
@require_POST
def mark_all_read(request):
    Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    return redirect("/notifications/")
