from django.conf import settings
from django.db import models


class LabTest(models.Model):
    name = models.CharField(max_length=100, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class LabOrder(models.Model):
    class Status(models.TextChoices):
        ORDERED = "ORDERED", "Ordered"
        SAMPLE_COLLECTED = "SAMPLE_COLLECTED", "Sample collected"
        PROCESSING = "PROCESSING", "Processing"
        REPORT_READY = "REPORT_READY", "Report ready"
        CANCELLED = "CANCELLED", "Cancelled"

    visit = models.ForeignKey(
        "visits.Visit",
        on_delete=models.PROTECT,
        related_name="lab_orders",
    )
    test = models.ForeignKey(
        LabTest,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ORDERED,
    )
    ordered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="lab_orders_made",
    )
    ordered_at = models.DateTimeField(auto_now_add=True)
    report_file = models.FileField(upload_to="lab_reports/%Y/%m/", blank=True)
    report_uploaded_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["visit", "test"],
                condition=~models.Q(status="CANCELLED"),
                name="one_active_order_per_test_per_visit",
            ),
        ]

    def __str__(self):
        return f"{self.visit.visit_id} - {self.test.name} ({self.get_status_display()})"
