# CarePath: Smart Hospital Patient Journey & Management Platform

A Django prototype that guides a patient through a hospital OPD visit:
registration, appointment, check-in, queue, consultation, laboratory, pharmacy and follow-up.

> **Status: prototype for one hospital (OPD only). Use dummy data only.**
> It is not ready for real patient data. See "Security and limitations" below.

## Tech stack

Python 3.12+ (required by Django 6), Django 6.1, SQLite, HTML/CSS/JavaScript, Bootstrap 5 (CDN).

## Roles and where they start

| Role | Start page | What they do |
|---|---|---|
| Patient | `/patient/` | Sign up, book/cancel appointments, QR check-in, see token, queue position and wait, notifications, lab reports, prescription, follow-ups |
| Receptionist | `/reception/` | Register patients (with duplicate warning), search, book/cancel, check in, walk-ins, token slip, doctor availability, daily QR |
| Doctor | `/doctor/` | Queue (call, skip, recall, complete), consultation notes, prescription, lab orders, review after lab, follow-up date, previous consultations |
| Lab staff | `/lab/` | Move tests through the steps, upload the report |
| Pharmacist | `/pharmacy/` | Prepare, mark ready, dispense prescriptions |
| Admin | `/hospital-admin/` | Daily counts (no patient details); full management in `/admin/` |

After login, `/home/` sends each role to its own page.

## The patient journey

1. Patient is registered (online sign-up, or by the receptionist).
2. Appointment is booked (patient or reception), or the patient comes as a walk-in.
3. Check-in: patient scans the daily QR (opens 60 minutes before the appointment) or the receptionist checks them in. A **Visit** and a **token** are created.
4. The visit enters the doctor's queue. The patient sees position and estimated wait; the waiting-area board (`/board/`) shows tokens only.
5. The doctor calls the patient, writes notes, prescribes, orders lab tests, optionally asks for a review after the reports.
6. Lab staff process the tests and upload reports. If a review was requested, the patient returns to the same doctor's queue (same visit).
7. The pharmacist prepares and dispenses the prescription.
8. The visit closes when everything is finished (rules below).

## Key rules

- **IDs:** Patient `CP-000001`, Visit `V-000001`, Appointment `AP-000001`. They come from the database number, so they never repeat.
- **Token:** numbered per doctor, per day, starting at 1.
- **One active appointment** per doctor slot, and one per patient per doctor per day (enforced by database constraints).
- **One open visit** per patient per doctor per day.
- **Queue:** only one patient with a doctor at a time; order is by time of joining the queue.
- **A visit is Completed only when:** the consultation is done, no review is pending, no lab test is pending, and the prescription (if any) is dispensed.
- **Reports** are never served from a public URL. `/reports/<id>/` checks who is asking (the patient, the visit's doctor, lab staff).
- **Notifications** are in-app only (no SMS or email).

## Project layout

| App | Purpose |
|---|---|
| `accounts` | Custom `User` with `role`; `/home/` role redirect |
| `patients` | `Patient`, registration form, duplicate matching |
| `hospital` | `Department`, `Doctor`, `DoctorSchedule`, `DoctorLeave`, doctor availability status |
| `appointments` | `Appointment`, free-slot calculation, booking service |
| `visits` | `Visit` (token, queue status), check-in, queue actions, closing rules, QR code, doctor queue, display board |
| `consultations` | `Consultation` (symptoms, diagnosis, notes, follow-up, review flag) |
| `lab` | `LabTest`, `LabOrder`, status service, report upload and protected download |
| `pharmacy` | `Prescription`, `PrescriptionItem`, dispensing service |
| `notifications` | `Notification` and the `notify_patient` helper |
| `portal` | Everything a patient sees |
| `reception` | Everything reception staff see |
| `adminpanel` | Admin overview with counts only |
| `config` | Settings, root URLs, test factories (`factories.py`), role access tests |

Business rules live in `services.py` / `queue.py` / `closing.py` files, not in views. Views only check access, call the service and show a message.

## Data model (overview)

```
User (role)
 ├─ Patient            0..1   (CP-ID; ONLINE or RECEPTION registration)
 └─ Doctor             0..1   ── Department; DoctorSchedule, DoctorLeave

Patient ──< Appointment (AP-ID) ──0..1── Visit
Patient ──< Visit (V-ID, token, queue_status, status)
Visit ──── Consultation (1)
Visit ──< LabOrder >── LabTest
Visit ──── Prescription (0..1) ──< PrescriptionItem
User ──< Notification
```

## URL map

Public: `/accounts/login/`, `/patient/signup/`, `/board/`.

| Area | URLs |
|---|---|
| Reception | `/reception/`, `register/`, `patients/`, `book/<patient>/`, `appointments/`, `appointments/<id>/check-in/` (POST), `appointments/<id>/cancel/` (POST), `walk-in/<patient>/`, `visits/<id>/slip/`, `doctors/`, `qr/` |
| Doctor | `/doctor/`, `call-next/` (POST), `visits/<id>/<skip|recall|complete|review>/` (POST), `consultation/<visit>/` |
| Patient | `/patient/`, `book/`, `check-in/`, `prescription/<visit>/`, `appointments/<id>/cancel/` (POST) |
| Lab | `/lab/`, `/lab/orders/<id>/status/` (POST), `/lab/orders/<id>/report/` (POST), `/reports/<id>/` |
| Pharmacy | `/pharmacy/`, `/pharmacy/prescriptions/<id>/status/` (POST) |
| Other | `/notifications/`, `/hospital-admin/`, `/admin/` |

## Run it on your computer (Windows PowerShell)

```powershell
git clone https://github.com/<your-username>/carepath.git
cd carepath
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Then open `http://127.0.0.1:8000/admin/` and set up:

1. Your superuser: set `role` to `ADMIN`.
2. Departments (name and location text for directions).
3. One user per staff member with the correct `role` (`RECEPTIONIST`, `DOCTOR`, `LAB_STAFF`, `PHARMACIST`).
4. For each doctor: a `Doctor` profile (user, department, room), then a weekly schedule and leave days.
5. Lab tests (the catalog doctors choose from).

## Tests

```powershell
python manage.py test
```

Tests use a temporary database and temporary media folder. They never touch `db.sqlite3` or `media/`.

## Production settings (environment variables)

By default `DEBUG` is on (local development). To run with production settings set:

| Variable | Meaning |
|---|---|
| `CAREPATH_DEBUG` | `false` for production |
| `CAREPATH_SECRET_KEY` | long random key (required when debug is off) |
| `CAREPATH_ALLOWED_HOSTS` | comma separated host names |

Check with: `python manage.py check --deploy`.

## Backups

Back up **both** `db.sqlite3` and the `media/` folder (lab reports). Backups contain personal data: store them as carefully as the database itself, and never commit them.

## Security and limitations

Not included yet: login rate limiting, password reset, phone OTP verification, audit log of who viewed what, virus scanning of uploads, consent and data-retention rules, HTTPS hosting setup, PostgreSQL, automatic backups, nurse/IPD/billing/stock, multi-language, ABDM integration. Review the privacy and legal requirements for your country before using real patient data.

## Ideas for next steps

PostgreSQL, deployment, audit log, login protection, password reset, refactor of older reception views to the shared decorator and `{% url %}` links, GitHub Actions to run the tests on every push.