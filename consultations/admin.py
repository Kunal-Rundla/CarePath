from django.contrib import admin

from .models import Consultation


@admin.register(Consultation)
class ConsultationAdmin(admin.ModelAdmin):
    list_display = ("visit", "follow_up_date", "review_after_lab", "updated_at")
    search_fields = ("visit__visit_id", "visit__patient__full_name", "diagnosis")
