from django.contrib import admin

from .models import Prescription, PrescriptionItem


class PrescriptionItemInline(admin.TabularInline):
    model = PrescriptionItem
    extra = 0


@admin.register(Prescription)
class PrescriptionAdmin(admin.ModelAdmin):
    list_display = ("visit", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("visit__visit_id", "visit__patient__full_name")
    readonly_fields = ("status", "released_at", "dispensed_at", "dispensed_by")
    inlines = [PrescriptionItemInline]