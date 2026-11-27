import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import UserRole
from apps.shuttle.models import Shuttle, ShuttleStatus
from apps.warehouse.models import OccupancyHistory, Pallet, WarehouseLocation

User = get_user_model()


class ShuttleAndSeedTests(APITestCase):
    def test_seed_wms_is_idempotent_and_populates_7_day_history(self):
        env_vars = {
            "SEED_ADMIN_USERNAME": "seed_admin",
            "SEED_ADMIN_EMAIL": "seed_admin@example.com",
            "SEED_ADMIN_PASSWORD": "SeedAdmin#Pass2026!",
            "SEED_TECH_USERNAME": "seed_tech",
            "SEED_TECH_EMAIL": "seed_tech@example.com",
            "SEED_TECH_PASSWORD": "SeedTech#Pass2026!",
            "SEED_AUDITOR_USERNAME": "seed_auditor",
            "SEED_AUDITOR_EMAIL": "seed_auditor@example.com",
            "SEED_AUDITOR_PASSWORD": "SeedAudit#Pass2026!",
        }
        with patch.dict(os.environ, env_vars, clear=False):
            call_command("seed_wms")
            first_pallet_count = Pallet.objects.count()
            first_history_count = OccupancyHistory.objects.count()
            first_shuttle_count = Shuttle.objects.count()

            # Second run must not duplicate anything
            call_command("seed_wms")

        self.assertEqual(WarehouseLocation.objects.count(), 25)
        self.assertEqual(User.objects.filter(username__startswith="seed_").count(), 3)
        self.assertEqual(Pallet.objects.count(), first_pallet_count)
        self.assertEqual(OccupancyHistory.objects.count(), 7)
        self.assertEqual(OccupancyHistory.objects.count(), first_history_count)
        self.assertEqual(Shuttle.objects.count(), first_shuttle_count)
        self.assertGreaterEqual(first_shuttle_count, 1)

        # Verify all roles can view shuttles, only admin can update
        auditor = User.objects.get(username="seed_auditor")
        self.client.force_authenticate(user=auditor)
        list_res = self.client.get(reverse("shuttle-list"))
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(list_res.data), 1)
        shuttle_id = list_res.data[0]["id"]

        patch_denied = self.client.patch(
            reverse("shuttle-detail", kwargs={"pk": shuttle_id}),
            {"status": ShuttleStatus.MAINTENANCE},
            format="json",
        )
        self.assertEqual(patch_denied.status_code, status.HTTP_403_FORBIDDEN)

        admin = User.objects.get(username="seed_admin")
        self.client.force_authenticate(user=admin)
        patch_ok = self.client.patch(
            reverse("shuttle-detail", kwargs={"pk": shuttle_id}),
            {"status": ShuttleStatus.CHARGING, "battery_percentage": 75},
            format="json",
        )
        self.assertEqual(patch_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_ok.data["battery_percentage"], 75)
