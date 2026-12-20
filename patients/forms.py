import re
from datetime import date

from django import forms

from .models import Patient


class ReceptionPatientForm(forms.ModelForm):
    class Meta:
        model = Patient
        fields = [
            "full_name",
            "date_of_birth",
            "dob_is_estimated",
            "gender",
            "phone_number",
            "address",
            "emergency_contact_name",
            "emergency_contact_phone",
        ]
        labels = {
            "full_name": "Full name",
            "date_of_birth": "Date of birth",
            "dob_is_estimated": "Date of birth is approximate",
            "phone_number": "Mobile number",
            "emergency_contact_name": "Emergency contact name",
            "emergency_contact_phone": "Emergency contact mobile",
        }
        help_texts = {
            "dob_is_estimated": "Tick this if the patient only knows their approximate age.",
        }
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}),
            "address": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["date_of_birth"].widget.attrs["max"] = date.today().isoformat()
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs["class"] = "form-check-input"
            elif isinstance(widget, forms.Select):
                widget.attrs["class"] = "form-select"
            else:
                widget.attrs["class"] = "form-control"

    @staticmethod
    def _clean_mobile(raw_value):
        digits = re.sub(r"\D", "", raw_value)
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        elif len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        if len(digits) != 10 or digits[0] not in "6789":
            raise forms.ValidationError("Enter a valid 10-digit mobile number.")
        return digits

    def clean_full_name(self):
        return " ".join(self.cleaned_data["full_name"].split())

    def clean_phone_number(self):
        return self._clean_mobile(self.cleaned_data["phone_number"])

    def clean_emergency_contact_phone(self):
        value = self.cleaned_data.get("emergency_contact_phone", "")
        if not value:
            return value
        return self._clean_mobile(value)