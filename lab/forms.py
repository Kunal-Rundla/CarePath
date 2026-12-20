from django import forms
from django.core.validators import FileExtensionValidator

MAX_REPORT_SIZE_MB = 5

FILE_SIGNATURES = {
    "pdf": (b"%PDF",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "png": (b"\x89PNG",),
}


class ReportUploadForm(forms.Form):
    report_file = forms.FileField(
        validators=[FileExtensionValidator(allowed_extensions=list(FILE_SIGNATURES))],
    )

    def clean_report_file(self):
        report = self.cleaned_data["report_file"]

        if report.size > MAX_REPORT_SIZE_MB * 1024 * 1024:
            raise forms.ValidationError(
                f"The file is too large. Maximum size is {MAX_REPORT_SIZE_MB} MB."
            )

        extension = report.name.rsplit(".", 1)[-1].lower()
        first_bytes = report.read(8)
        report.seek(0)
        if not first_bytes.startswith(FILE_SIGNATURES[extension]):
            raise forms.ValidationError(
                f"This file does not look like a real .{extension} file."
            )

        return report