from django.contrib import admin

from .models import Appointment


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "patient",
        "doctor",
        "appointment_date",
        "start_time",
        "status",
    )
    list_filter = ("status", "appointment_date", "doctor")
    search_fields = (
        "reference",
        "patient__full_name",
        "patient__patient_id",
        "patient__phone_number",
    )
    readonly_fields = ("reference",)
    date_hierarchy = "appointment_date"
