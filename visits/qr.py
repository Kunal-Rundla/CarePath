from django.core import signing
from django.utils import timezone


def make_checkin_code(on_date=None):
    signer = signing.Signer(salt="carepath-checkin")
    on_date = on_date or timezone.localdate()
    return signer.sign(on_date.isoformat())


def is_valid_checkin_code(code):
    signer = signing.Signer(salt="carepath-checkin")
    try:
        value = signer.unsign(code or "")
    except signing.BadSignature:
        return False
    return value == timezone.localdate().isoformat()