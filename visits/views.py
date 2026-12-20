from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .decorators import doctor_required
from .models import Visit
from .queue import (
    ACTIVE_QUEUE_STATUSES,
    QueueError,
    call_next,
    complete_visit,
    recall_visit,

    send_back_for_review,
    skip_visit,
)

QUEUE_ACTIONS = {
    "skip": (skip_visit, "skipped"),
    "recall": (recall_visit, "recalled"),
    "complete": (complete_visit, "completed"),
   "review": (send_back_for_review, "sent back to the queue for review"),
}


@doctor_required
def doctor_queue(request):
    doctor = request.doctor
    today = timezone.localdate()

    todays_visits = Visit.objects.filter(doctor=doctor, visit_date=today).select_related("patient")

    current = todays_visits.filter(queue_status__in=ACTIVE_QUEUE_STATUSES).first()
    waiting = todays_visits.filter(
        status=Visit.Status.OPEN,
        queue_status=Visit.QueueStatus.WAITING,
    ).order_by("queue_joined_at", "token_number")
    skipped = todays_visits.filter(queue_status=Visit.QueueStatus.SKIPPED).order_by("token_number")
    done = todays_visits.filter(queue_status=Visit.QueueStatus.DONE).order_by("-updated_at")
    awaiting = []
    awaiting_visits = (
        Visit.objects.filter(
            doctor=doctor,
            status=Visit.Status.OPEN,
            queue_status=Visit.QueueStatus.DONE,
            consultation__review_after_lab=True,
            lab_orders__status__in=["ORDERED", "SAMPLE_COLLECTED", "PROCESSING", "REPORT_READY"],
        )
        .select_related("patient")
        .prefetch_related("lab_orders__test")
        .distinct()
        .order_by("visit_date", "token_number")
    )
    for awaiting_visit in awaiting_visits:
        orders = [o for o in awaiting_visit.lab_orders.all() if o.status != "CANCELLED"]
        all_ready = bool(orders) and all(o.status == "REPORT_READY" for o in orders)
        awaiting.append(
            {
                "visit": awaiting_visit,
                "orders": orders,
                "can_send_back": all_ready and awaiting_visit.visit_date == today,
                "earlier_day": awaiting_visit.visit_date != today,
            }
        )
   

    return render(
        request,
        "doctor/queue.html",
        {
            "doctor": doctor,
            "today": today,
            "current": current,
            "waiting": waiting,
            "skipped": skipped,
            "done": done,
            "awaiting": awaiting,
        },
    )


@doctor_required
@require_POST
def call_next_patient(request):
    try:
        visit = call_next(request.doctor)
    except QueueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Called token {visit.token_number}: {visit.patient.full_name}.")
    return redirect("/doctor/")


@doctor_required
@require_POST
def visit_action(request, visit_pk, action):
    if action not in QUEUE_ACTIONS:
        raise Http404("Unknown action")

    handler, done_word = QUEUE_ACTIONS[action]
    visit = get_object_or_404(Visit, pk=visit_pk, doctor=request.doctor)

    try:
        handler(visit)
    except QueueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Token {visit.token_number} {done_word}.")
    return redirect("/doctor/")

def display_board(request):
    today = timezone.localdate()

    visits = (
        Visit.objects.filter(visit_date=today, status=Visit.Status.OPEN)
                .exclude(queue_status=Visit.QueueStatus.DONE)
        .select_related("doctor__user", "doctor__department")
        .order_by(
            "doctor__department__name",
            "doctor__user__first_name",
            "doctor_id",
            "queue_joined_at",
            "token_number",
        )
    )

    boards = {}
    for visit in visits:
        board = boards.setdefault(
            visit.doctor_id,
            {"doctor": visit.doctor, "now_serving": None, "waiting": [], "skipped": []},
        )
        if visit.queue_status in ACTIVE_QUEUE_STATUSES:
            board["now_serving"] = visit.token_number
        elif visit.queue_status == Visit.QueueStatus.WAITING:
            board["waiting"].append(visit.token_number)
        elif visit.queue_status == Visit.QueueStatus.SKIPPED:
            board["skipped"].append(visit.token_number)

    board_rows = list(boards.values())
    for board in board_rows:
        board["waiting_count"] = len(board["waiting"])

    return render(request, "doctor/display_board.html", {"boards": board_rows})