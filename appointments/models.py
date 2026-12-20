from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction

# Statuses that "use up" a slot. Cancelled / no-show appointments free the slot.
ACTIVE_STATUSES = ("BOOKED", "CHECKED_IN")


class Appointment(models.Model):
    class Status(models.TextChoices):
        BOOKED = "BOOKED", "Booked"
        CHECKED_IN = "CHECKED_IN", "Checked in"
        CANCELLED = "CANCELLED", "Cancelled"
        NO_SHOW = "NO_SHOW", "No-show"

    reference = models.CharField(
        max_length=20,
        unique=True,
        null=True,
        blank=True,
        editable=False,
    )
    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.PROTECT,
        related_name="appointments",
    )
    doctor = models.ForeignKey(
        "hospital.Doctor",
        on_delete=models.PROTECT,
        related_name="appointments",
    )
    appointment_date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    status = models.CharField(
        max_length=15,
        choices=Status.choices,
        default=Status.BOOKED,
    )
    reason = models.CharField(max_length=200, blank=True)
    booked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="booked_appointments",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["appointment_date", "start_time"]
        constraints = [
            models.UniqueConstraint(
                fields=["doctor", "appointment_date", "start_time"],
                condition=models.Q(status__in=ACTIVE_STATUSES),
                name="unique_active_slot_per_doctor",
            ),
            models.UniqueConstraint(
                fields=["patient", "doctor", "appointment_date"],
                condition=models.Q(status__in=ACTIVE_STATUSES),
                name="one_active_appointment_per_patient_doctor_day",
            ),
        ]

    def __str__(self):
        return (
            f"{self.reference} - {self.patient.full_name} with {self.doctor} "
            f"on {self.appointment_date:%d %b %Y} {self.start_time:%H:%M}"
        )

    def clean(self):
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError({"end_time": "End time must be after start time."})

    def save(self, *args, **kwargs):
        with transaction.atomic():
            super().save(*args, **kwargs)

            if not self.reference:
                self.reference = f"AP-{self.pk:06d}"
                super().save(update_fields=["reference"])
