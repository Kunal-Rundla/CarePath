from .models import Notification


def notify(user, message, link=""):
    if user is None:
        return None
    return Notification.objects.create(user=user, message=message[:255], link=link)


def notify_patient(patient, message, link="/patient/"):
    # Walk-in patients may have no login account. Nothing to notify then.
    if patient.user_id is None:
        return None
    return Notification.objects.create(
        user_id=patient.user_id,
        message=message[:255],
        link=link,
    )