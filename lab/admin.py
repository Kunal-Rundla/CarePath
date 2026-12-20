from django.contrib import admin

from .models import LabOrder, LabTest


@admin.register(LabTest)
class LabTestAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active")
    search_fields = ("name",)


@admin.register(LabOrder)
class LabOrderAdmin(admin.ModelAdmin):
    list_display = ("visit", "test", "status", "ordered_at")
    list_filter = ("status", "test")
    search_fields = ("visit__visit_id", "visit__patient__full_name")
    readonly_fields = ("status", "report_uploaded_at")
    exclude = ("report_file",)
