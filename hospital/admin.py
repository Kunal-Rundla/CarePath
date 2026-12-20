from django.contrib import admin

from .models import Department, Doctor, DoctorLeave, DoctorSchedule


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "location", "is_active")
    search_fields = ("name",)


class DoctorScheduleInline(admin.TabularInline):
    model = DoctorSchedule
    extra = 1


class DoctorLeaveInline(admin.TabularInline):
    model = DoctorLeave
    fields = ("date", "reason")
    extra = 0


@admin.register(Doctor)
class DoctorAdmin(admin.ModelAdmin):
    list_display = (
        "__str__",
        "department",
        "specialization",
        "room_number",
        "current_status",
        "is_active",
    )
    list_filter = ("department", "current_status", "is_active")
    search_fields = (
        "user__username",
        "user__first_name",
        "user__last_name",
        "specialization",
    )
    inlines = [DoctorScheduleInline, DoctorLeaveInline]