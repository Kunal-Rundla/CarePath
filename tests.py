from django.test import TestCase

from config.factories import make_doctor, make_patient, make_user
from visits.services import create_walk_in_visit

PAGES = {
    "/reception/": "RECEPTIONIST",
    "/doctor/": "DOCTOR",
    "/patient/": "PATIENT",
    "/lab/": "LAB_STAFF",
    "/pharmacy/": "PHARMACIST",
    "/hospital-admin/": "ADMIN",
}


class RoleAccessTests(TestCase):
    def setUp(self):
        self.users = {
            "RECEPTIONIST": make_user("t_rec", "RECEPTIONIST"),
            "LAB_STAFF": make_user("t_lab", "LAB_STAFF"),
            "PHARMACIST": make_user("t_pharm", "PHARMACIST"),
            "ADMIN": make_user("t_admin", "ADMIN"),
            "DOCTOR": make_doctor("t_doc").user,
            "PATIENT": make_patient(with_login=True).user,
        }

    def test_each_role_can_open_its_own_page(self):
        for url, role in PAGES.items():
            with self.subTest(url=url, role=role):
                self.client.force_login(self.users[role])
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_every_other_role_is_refused(self):
        for url, allowed_role in PAGES.items():
            for role, user in self.users.items():
                if role == allowed_role:
                    continue
                with self.subTest(url=url, role=role):
                    self.client.force_login(user)
                    self.assertEqual(self.client.get(url).status_code, 403)

    def test_a_visitor_who_is_not_logged_in_is_sent_to_the_login_page(self):
        for url in PAGES:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response["Location"].startswith("/accounts/login/"))

    def test_actions_that_change_data_refuse_a_plain_get(self):
        self.client.force_login(self.users["RECEPTIONIST"])
        self.assertEqual(self.client.get("/reception/appointments/1/check-in/").status_code, 405)
        self.client.force_login(self.users["DOCTOR"])
        self.assertEqual(self.client.get("/doctor/call-next/").status_code, 405)
        self.client.force_login(self.users["PHARMACIST"])
        self.assertEqual(self.client.get("/pharmacy/prescriptions/1/status/").status_code, 405)


class PrivacyTests(TestCase):
    def setUp(self):
        self.receptionist = make_user("rec1", "RECEPTIONIST")
        self.doctor = make_doctor("dr_a")
        self.patient = make_patient(name="Secretname Patient")
        self.visit = create_walk_in_visit(
            patient=self.patient,
            doctor=self.doctor,
            checked_in_by=self.receptionist,
        )

    def test_the_display_board_is_public_and_shows_no_patient_details(self):
        response = self.client.get("/board/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Now serving")
        self.assertNotContains(response, "Secretname")
        self.assertNotContains(response, self.patient.patient_id)
        self.assertNotContains(response, self.patient.phone_number)

    def test_the_admin_overview_shows_only_counts(self):
        self.client.force_login(make_user("t_admin", "ADMIN"))
        response = self.client.get("/hospital-admin/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Secretname")
        self.assertNotContains(response, self.patient.patient_id)


class DoctorIsolationTests(TestCase):
    def test_a_doctor_cannot_open_another_doctors_consultation(self):
        receptionist = make_user("rec1", "RECEPTIONIST")
        doctor_a = make_doctor("dr_a")
        doctor_b = make_doctor("dr_b")
        visit = create_walk_in_visit(
            patient=make_patient(), doctor=doctor_a, checked_in_by=receptionist
        )

        self.client.force_login(doctor_b.user)
        self.assertEqual(self.client.get(f"/doctor/consultation/{visit.pk}/").status_code, 404)

        self.client.force_login(doctor_a.user)
        self.assertEqual(self.client.get(f"/doctor/consultation/{visit.pk}/").status_code, 200)