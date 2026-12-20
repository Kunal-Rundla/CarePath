from django.conf import settings
from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator

class Department(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    location = models.CharField(
        max_length=100,
        blank=True,
        help_text="For directions, e.g. Floor 1, Wing B",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Doctor(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="doctor_profile",
        limit_choices_to={"role": "DOCTOR"},
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="doctors",
    )
    specialization = models.CharField(max_length=100)
    qualification = models.CharField(max_length=150)
    experience_years = models.PositiveSmallIntegerField(default=0)
    room_number = models.CharField(max_length=20, blank=True)
    is_active = models.BooleanField(default=True)
    class AvailabilityStatus(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        IN_CONSULTATION = "IN_CONSULTATION", "In consultation"
        ON_BREAK = "ON_BREAK", "On break"
        NOT_IN_TODAY = "NOT_IN_TODAY", "Not in today"

    current_status = models.CharField(
        max_length=20,
        choices=AvailabilityStatus.choices,
        default=AvailabilityStatus.NOT_IN_TODAY,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        name = self.user.get_full_name() or self.user.username
        return f"Dr. {name} ({self.department})"
    
    @property
    def display_name(self):
        name = self.user.get_full_name() or self.user.username
        return f"Dr. {name}"

    @property
    def location_text(self):
        parts = [self.department.name]
        if self.department.location:
            parts.append(self.department.location)
        if self.room_number:
            parts.append(f"Room {self.room_number}")
        return ", ".join(parts)

class DoctorSchedule(models.Model):
    class Weekday(models.IntegerChoices):
        MONDAY = 0, "Monday"
        TUESDAY = 1, "Tuesday"
        WEDNESDAY = 2, "Wednesday"
        THURSDAY = 3, "Thursday"
        FRIDAY = 4, "Friday"
        SATURDAY = 5, "Saturday"
        SUNDAY = 6, "Sunday"

    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.CASCADE,
        related_name="schedules",
    )
    weekday = models.PositiveSmallIntegerField(choices=Weekday.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()
    slot_minutes = models.PositiveSmallIntegerField(
        default=15,
        validators=[MinValueValidator(5), MaxValueValidator(120)],
        help_text="Minutes per patient (one appointment slot)",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["doctor", "weekday", "start_time"]

    def __str__(self):
        return (
            f"{self.doctor} - {self.get_weekday_display()} "
            f"{self.start_time:%H:%M}-{self.end_time:%H:%M}"
        )

    def clean(self):
        if not (self.start_time and self.end_time):
            return

        if self.end_time <= self.start_time:
            raise ValidationError({"end_time": "End time must be after start time."})

        if self.doctor_id and self.weekday is not None:
            overlapping = DoctorSchedule.objects.filter(
                doctor_id=self.doctor_id,
                weekday=self.weekday,
                start_time__lt=self.end_time,
                end_time__gt=self.start_time,
            ).exclude(pk=self.pk)

            if overlapping.exists():
                raise ValidationError(
                    "This session overlaps with another session of the same doctor on this day."
                )

class DoctorLeave(models.Model):
    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.CASCADE,
        related_name="leaves",
    )
    date = models.DateField(null = True, blank = True)
    reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(
                fields=["doctor", "date"],
                name="unique_doctor_leave_date",
            ),
        ]

    def __str__(self):
        return f"{self.doctor} - leave on {self.date:%d %b %Y}"
