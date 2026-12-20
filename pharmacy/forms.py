from django import forms
from django.forms import inlineformset_factory

from .models import Prescription, PrescriptionItem


class PrescriptionItemForm(forms.ModelForm):
    class Meta:
        model = PrescriptionItem
        fields = ["medicine_name", "dosage", "frequency", "duration", "instructions"]
        widgets = {
            "medicine_name": forms.TextInput(attrs={"placeholder": "e.g. Paracetamol"}),
            "dosage": forms.TextInput(attrs={"placeholder": "500 mg"}),
            "frequency": forms.TextInput(attrs={"placeholder": "1-0-1"}),
            "duration": forms.TextInput(attrs={"placeholder": "5 days"}),
            "instructions": forms.TextInput(attrs={"placeholder": "After food"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control form-control-sm"

    def clean_medicine_name(self):
        return " ".join(self.cleaned_data["medicine_name"].split())


PrescriptionItemFormSet = inlineformset_factory(
    Prescription,
    PrescriptionItem,
    form=PrescriptionItemForm,
    extra=3,
    can_delete=True,
)