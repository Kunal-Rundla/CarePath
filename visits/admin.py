from django.contrib import admin

from .models import Visit


@admin.register(Visit)
class VisitAdmin(admin.ModelAdmin):
    list_display = (
        "visit_id",
        "patient",
        "doctor",
        "visit_date",
        "token_number",
        "source",
        "status",
        "queue_status",
    )
    list_filter = ("visit_date", "doctor", "source", "status", "queue_status")
    search_fields = (
        "visit_id",
        "patient__full_name",
        "patient__patient_id",
        "patient__phone_number",
    )
    readonly_fields = ("visit_id", "checked_in_at", "updated_at")
    date_hierarchy = "visit_date"
