from django.contrib import admin
from .models import Patient


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):

    list_display = (
        "patient_id",
        "full_name",
        "phone_number",
        "gender",
        "registration_source",
        "is_active",
        "created_at",
    )

    search_fields = (
        "patient_id",
        "full_name",
        "phone_number",
    )

    list_filter = (
        "gender",
        "registration_source",
        "is_active",
    )

    readonly_fields = (
        "patient_id",
        "created_at",
        "updated_at",
    )
