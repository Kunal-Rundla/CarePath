from django.conf import settings
from django.db import models, transaction
from django.utils import timezone


class Visit(models.Model):
    class Source(models.TextChoices):
        APPOINTMENT = "APPOINTMENT", "Appointment"
        WALK_IN = "WALK_IN", "Walk-in"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    class QueueStatus(models.TextChoices):
        WAITING = "WAITING", "Waiting"
        CALLED = "CALLED", "Called"
        IN_CONSULTATION = "IN_CONSULTATION", "In consultation"
        SKIPPED = "SKIPPED", "Skipped"
        DONE = "DONE", "Consultation done"

    class CheckInMethod(models.TextChoices):
        QR = "QR", "QR code"
        MANUAL = "MANUAL", "Manual (reception)"

    visit_id = models.CharField(
        max_length=20,
        unique=True,
        null=True,
        blank=True,
        editable=False,
    )
    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.PROTECT,
        related_name="visits",
    )
    doctor = models.ForeignKey(
        "hospital.Doctor",
        on_delete=models.PROTECT,
        related_name="visits",
    )
    appointment = models.OneToOneField(
        "appointments.Appointment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="visit",
    )
    source = models.CharField(max_length=15, choices=Source.choices)
    visit_date = models.DateField()
    token_number = models.PositiveIntegerField()
    reason = models.CharField(max_length=200, blank=True)

    status = models.CharField(
        max_length=15,
        choices=Status.choices,
        default=Status.OPEN,
    )
    queue_status = models.CharField(
        max_length=20,
        choices=QueueStatus.choices,
        default=QueueStatus.WAITING,
    )
    queue_joined_at = models.DateTimeField(default=timezone.now)
    near_turn_notified = models.BooleanField(default=False)
    
    check_in_method = models.CharField(max_length=10, choices=CheckInMethod.choices)
    checked_in_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="checked_in_visits",
    )
    checked_in_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["visit_date", "token_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["doctor", "visit_date", "token_number"],
                name="unique_token_per_doctor_day",
            ),
            models.UniqueConstraint(
                fields=["patient", "doctor", "visit_date"],
                condition=models.Q(status="OPEN"),
                name="one_open_visit_per_patient_doctor_day",
            ),
        ]

    def __str__(self):
        return f"{self.visit_id} - {self.patient.full_name} (Token {self.token_number})"

    def save(self, *args, **kwargs):
        with transaction.atomic():
            super().save(*args, **kwargs)

            if not self.visit_id:
                self.visit_id = f"V-{self.pk:06d}"
                super().save(update_fields=["visit_id"])