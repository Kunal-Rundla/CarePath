from datetime import timedelta

from django import forms

from lab.models import LabOrder, LabTest

from .models import Consultation


class ConsultationForm(forms.ModelForm):
    lab_tests = forms.ModelMultipleChoiceField(
        queryset=LabTest.objects.none(),
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Order lab tests",
    )

    class Meta:
        model = Consultation
        fields = ["symptoms", "diagnosis", "notes", "follow_up_date", "review_after_lab"]
        widgets = {
            "symptoms": forms.Textarea(attrs={"rows": 3}),
            "diagnosis": forms.Textarea(attrs={"rows": 2}),
            "notes": forms.Textarea(attrs={"rows": 3}),
            "follow_up_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, visit, **kwargs):
        super().__init__(*args, **kwargs)
        self.visit = visit

        earliest = visit.visit_date + timedelta(days=1)
        self.fields["follow_up_date"].widget.attrs["min"] = earliest.isoformat()

        already_ordered = (
            LabOrder.objects.filter(visit=visit)
            .exclude(status=LabOrder.Status.CANCELLED)
            .values_list("test_id", flat=True)
        )
        self.fields["lab_tests"].queryset = LabTest.objects.filter(is_active=True).exclude(
            pk__in=already_ordered
        )

        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, (forms.CheckboxSelectMultiple, forms.CheckboxInput)):
                widget.attrs["class"] = "form-check-input"
            else:
                widget.attrs["class"] = "form-control"

    def clean_follow_up_date(self):
        value = self.cleaned_data.get("follow_up_date")
        if value and value <= self.visit.visit_date:
            raise forms.ValidationError("Follow-up date must be after today's visit.")
        return value

    def clean(self):
        cleaned_data = super().clean()

        if cleaned_data.get("review_after_lab"):
            selected = cleaned_data.get("lab_tests")
            has_existing = (
                LabOrder.objects.filter(visit=self.visit)
                .exclude(status=LabOrder.Status.CANCELLED)
                .exists()
            )
            if not selected and not has_existing:
                self.add_error(
                    "review_after_lab",
                    "Order at least one lab test, or untick this option.",
                )

        return cleaned_data