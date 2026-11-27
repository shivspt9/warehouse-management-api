from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import UserRole

User = get_user_model()


class AuthenticationAndRBACTests(APITestCase):
    def setUp(self):
        self.admin_password = "AdminTest#Pass2026"
        self.tech_password = "TechTest#Pass2026"
        self.auditor_password = "AuditTest#Pass2026"

        self.admin = User.objects.create_user(
            username="admin_test",
            email="admin_test@example.com",
            full_name="Admin Tester",
            role=UserRole.ADMIN,
            password=self.admin_password,
        )
        self.tech = User.objects.create_user(
            username="tech_test",
            email="tech_test@example.com",
            full_name="Tech Tester",
            role=UserRole.TECHNICIAN,
            password=self.tech_password,
        )
        self.auditor = User.objects.create_user(
            username="auditor_test",
            email="auditor_test@example.com",
            full_name="Auditor Tester",
            role=UserRole.AUDITOR,
            password=self.auditor_password,
        )

    def _login(self, username: str, password: str):
        return self.client.post(
            reverse("auth-login"),
            {"username": username, "password": password},
            format="json",
        )

    def test_health_check_public(self):
        res = self.client.get(reverse("health-check"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["status"], "ok")
        self.assertEqual(res.data["database"], "connected")

    def test_login_logout_refresh_and_me(self):
        res = self._login("admin_test", self.admin_password)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("access", res.data)
        self.assertIn("refresh", res.data)
        self.assertEqual(res.data["user"]["role"], UserRole.ADMIN)
        self.assertNotIn("password", res.data["user"])

        access = res.data["access"]
        refresh = res.data["refresh"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        me_res = self.client.get(reverse("auth-me"))
        self.assertEqual(me_res.status_code, status.HTTP_200_OK)
        self.assertEqual(me_res.data["username"], "admin_test")
        self.assertNotIn("password", me_res.data)

        logout_res = self.client.post(reverse("auth-logout"), {"refresh": refresh}, format="json")
        self.assertEqual(logout_res.status_code, status.HTTP_200_OK)

        refresh_after_logout = self.client.post(
            reverse("auth-refresh"), {"refresh": refresh}, format="json"
        )
        self.assertEqual(refresh_after_logout.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_invalid_credentials_rejected(self):
        res = self._login("admin_test", "WrongPass#999")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_unauthenticated_access_rejected(self):
        for url_name in ("location-list", "dashboard-stats", "user-list", "shuttle-list"):
            res = self.client.get(reverse(url_name))
            self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_admin_user_management_lifecycle_and_rbac(self):
        tech_login = self._login("tech_test", self.tech_password)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tech_login.data['access']}")
        self.assertEqual(self.client.get(reverse("user-list")).status_code, status.HTTP_403_FORBIDDEN)

        aud_login = self._login("auditor_test", self.auditor_password)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {aud_login.data['access']}")
        self.assertEqual(self.client.get(reverse("user-list")).status_code, status.HTTP_403_FORBIDDEN)

        admin_login = self._login("admin_test", self.admin_password)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_login.data['access']}")

        create_res = self.client.post(
            reverse("user-list"),
            {
                "username": "new_tech_user",
                "email": "newtech@example.com",
                "full_name": "New Tech",
                "role": UserRole.TECHNICIAN,
                "password": "StrongUser#2026!",
            },
            format="json",
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        self.assertNotIn("password", create_res.data)
        new_user_id = create_res.data["id"]

        # Search users
        search_res = self.client.get(reverse("user-list"), {"search": "new_tech"})
        self.assertEqual(search_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(search_res.data), 1)
        self.assertNotIn("password", search_res.data[0])

        # Reset password
        reset_res = self.client.post(
            reverse("user-reset-password", kwargs={"pk": new_user_id}),
            {"new_password": "ResetUser#2026!", "confirm_password": "ResetUser#2026!"},
            format="json",
        )
        self.assertEqual(reset_res.status_code, status.HTTP_200_OK)
        self.assertNotIn("password", reset_res.data["user"])

        # Login with new password
        self.client.credentials()
        new_login = self._login("new_tech_user", "ResetUser#2026!")
        self.assertEqual(new_login.status_code, status.HTTP_200_OK)
        new_token = new_login.data["access"]

        # Deactivate user -> existing token is rejected & new login blocked
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_login.data['access']}")
        deact_res = self.client.patch(
            reverse("user-detail", kwargs={"pk": new_user_id}),
            {"is_active": False, "role": UserRole.AUDITOR},
            format="json",
        )
        self.assertEqual(deact_res.status_code, status.HTTP_200_OK)
        self.assertFalse(deact_res.data["is_active"])
        self.assertEqual(deact_res.data["role"], UserRole.AUDITOR)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {new_token}")
        self.assertEqual(self.client.get(reverse("auth-me")).status_code, status.HTTP_401_UNAUTHORIZED)
        self.client.credentials()
        self.assertEqual(
            self._login("new_tech_user", "ResetUser#2026!").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        # Admin cannot deactivate or delete themselves
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_login.data['access']}")
        self_deact = self.client.patch(
            reverse("user-detail", kwargs={"pk": self.admin.pk}),
            {"is_active": False},
            format="json",
        )
        self.assertEqual(self_deact.status_code, status.HTTP_400_BAD_REQUEST)
        self_del = self.client.delete(reverse("user-detail", kwargs={"pk": self.admin.pk}))
        self.assertEqual(self_del.status_code, status.HTTP_400_BAD_REQUEST)

        # Admin can delete another user
        del_res = self.client.delete(reverse("user-detail", kwargs={"pk": new_user_id}))
        self.assertEqual(del_res.status_code, status.HTTP_200_OK)
