from django.db import models


class Consultation(models.Model):
    visit = models.OneToOneField(
        "visits.Visit",
        on_delete=models.PROTECT,
        related_name="consultation",
    )
    symptoms = models.TextField("Symptoms / complaints", blank=True)
    diagnosis = models.TextField(blank=True)
    notes = models.TextField("Advice / notes", blank=True)
    follow_up_date = models.DateField(null=True, blank=True)
    review_after_lab = models.BooleanField("Review needed after lab reports", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Consultation for {self.visit.visit_id}"
