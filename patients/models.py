from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone
import re


def normalize_phone(raw_number):
    """Remove spaces, symbols and Indian country code from phone number."""
    digits = re.sub(r"\D", "", raw_number or "")

    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]

    return digits


class Patient(models.Model):

    # Registration source
    class RegistrationSource(models.TextChoices):
        ONLINE = "ONLINE", "Online"
        RECEPTION = "RECEPTION", "Reception"

    # Gender choices
    class Gender(models.TextChoices):
        MALE = "MALE", "Male"
        FEMALE = "FEMALE", "Female"
        OTHER = "OTHER", "Other"

    # Unique hospital ID
    patient_id = models.CharField(
        max_length=20,
        unique=True,
        null=True,
        blank=True,
        editable=False,
    )

    # Link with User account
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="patient_profile",
    )

    registration_source = models.CharField(
        max_length=10,
        choices=RegistrationSource.choices,
    )

    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="registered_patients",
    )

    # Personal information
    full_name = models.CharField(max_length=150)
    date_of_birth = models.DateField()
    dob_is_estimated = models.BooleanField(default=False)

    gender = models.CharField(
        max_length=10,
        choices=Gender.choices,
    )

    phone_number = models.CharField(max_length=15)
    address = models.TextField(blank=True)

    emergency_contact_name = models.CharField(
        max_length=150,
        blank=True,
    )

    emergency_contact_phone = models.CharField(
        max_length=15,
        blank=True,
    )

    # Record status and timestamps
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.patient_id} - {self.full_name}"

    def clean(self):
        super().clean()

        if self.date_of_birth and self.date_of_birth > timezone.localdate():
            raise ValidationError({
                "date_of_birth": "Date of birth cannot be in the future."
            })

        if self.user_id and self.user.role != self.user.Role.PATIENT:
            raise ValidationError({
                "user": "Only a Patient account can be linked here."
            })

        if self.phone_number and len(normalize_phone(self.phone_number)) != 10:
            raise ValidationError({
                "phone_number": "Enter a valid 10-digit mobile number."
            })

    def save(self, *args, **kwargs):
        self.full_name = " ".join(self.full_name.split())
        self.phone_number = normalize_phone(self.phone_number)

        if self.emergency_contact_phone:
            self.emergency_contact_phone = normalize_phone(
                self.emergency_contact_phone
            )

        with transaction.atomic():
            super().save(*args, **kwargs)

            if not self.patient_id:
                self.patient_id = f"CP-{self.pk:06d}"
                super().save(update_fields=["patient_id"])
