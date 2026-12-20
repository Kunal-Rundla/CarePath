from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

from patients.forms import ReceptionPatientForm

User = get_user_model()


class PatientSignUpForm(ReceptionPatientForm):
    username = forms.CharField(max_length=150)
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Confirm password", widget=forms.PasswordInput)

    field_order = [
        "username",
        "password1",
        "password2",
        "full_name",
        "date_of_birth",
        "dob_is_estimated",
        "gender",
        "phone_number",
        "address",
        "emergency_contact_name",
        "emergency_contact_phone",
    ]

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("This username is already taken.")
        return username

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")

        if password1 and password2:
            if password1 != password2:
                self.add_error("password2", "The two passwords do not match.")
            else:
                try:
                    validate_password(password1)
                except forms.ValidationError as error:
                    self.add_error("password1", error)

        return cleaned_data