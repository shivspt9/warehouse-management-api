from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import UserRole
from apps.warehouse.models import LocationStatus, LocationType, Pallet, WarehouseTransaction

User = get_user_model()


class WarehouseOperationsTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="wh_admin",
            role=UserRole.ADMIN,
            password="Admin#Pass2026",
        )
        self.tech = User.objects.create_user(
            username="wh_tech",
            role=UserRole.TECHNICIAN,
            password="Tech#Pass2026",
        )
        self.auditor = User.objects.create_user(
            username="wh_auditor",
            role=UserRole.AUDITOR,
            password="Audit#Pass2026",
        )

    def _auth_as(self, user):
        self.client.force_authenticate(user=user)

    def test_grid_initializes_5x5_with_transfer_point_a1(self):
        self._auth_as(self.auditor)
        res = self.client.get(reverse("location-list"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data["locations"]), 25)
        self.assertEqual(res.data["summary"]["total_storage_locations"], 24)
        self.assertEqual(res.data["summary"]["occupied_count"], 0)
        self.assertEqual(res.data["summary"]["free_count"], 24)
        self.assertEqual(res.data["summary"]["occupancy_percentage"], 0.0)

        a1 = next(loc for loc in res.data["locations"] if loc["code"] == "A1")
        self.assertEqual(a1["location_type"], LocationType.TRANSFER_POINT)
        self.assertEqual(a1["status"], LocationStatus.TRANSFER)

    def test_load_and_unload_pallet_workflow_and_validation(self):
        # Auditor cannot load
        self._auth_as(self.auditor)
        auditor_load = self.client.post(
            reverse("pallet-load"),
            {
                "pallet_number": "PLT-AUD-1",
                "barcode": "BC-AUD-1",
                "item_name": "Blocked Item",
                "quantity": 5,
                "location_code": "B2",
            },
            format="json",
        )
        self.assertEqual(auditor_load.status_code, status.HTTP_403_FORBIDDEN)

        # Technician validates invalid payloads
        self._auth_as(self.tech)

        # Reject A1 destination
        a1_res = self.client.post(
            reverse("pallet-load"),
            {
                "pallet_number": "PLT-A1",
                "barcode": "BC-A1",
                "item_name": "Motors",
                "quantity": 5,
                "location_code": "A1",
            },
            format="json",
        )
        self.assertEqual(a1_res.status_code, status.HTTP_400_BAD_REQUEST)

        # Reject negative / zero quantity
        neg_res = self.client.post(
            reverse("pallet-load"),
            {
                "pallet_number": "PLT-NEG",
                "barcode": "BC-NEG",
                "item_name": "Motors",
                "quantity": 0,
                "location_code": "B2",
            },
            format="json",
        )
        self.assertEqual(neg_res.status_code, status.HTTP_400_BAD_REQUEST)

        # Valid load by Technician
        load_res = self.client.post(
            reverse("pallet-load"),
            {
                "pallet_number": "PLT-2001",
                "barcode": "BC-2001",
                "item_name": "Servo Drive Unit",
                "quantity": 15,
                "location_code": "B2",
            },
            format="json",
        )
        self.assertEqual(load_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(load_res.data["location"]["status"], LocationStatus.OCCUPIED)
        self.assertEqual(load_res.data["summary"]["occupied_count"], 1)
        self.assertEqual(load_res.data["summary"]["free_count"], 23)

        # Reject duplicate pallet number
        dup_pallet = self.client.post(
            reverse("pallet-load"),
            {
                "pallet_number": "PLT-2001",
                "barcode": "BC-OTHER",
                "item_name": "Servo Drive Unit",
                "quantity": 5,
                "location_code": "C3",
            },
            format="json",
        )
        self.assertEqual(dup_pallet.status_code, status.HTTP_409_CONFLICT)

        # Reject duplicate barcode
        dup_barcode = self.client.post(
            reverse("pallet-load"),
            {
                "pallet_number": "PLT-2002",
                "barcode": "BC-2001",
                "item_name": "Servo Drive Unit",
                "quantity": 5,
                "location_code": "C3",
            },
            format="json",
        )
        self.assertEqual(dup_barcode.status_code, status.HTTP_409_CONFLICT)

        # Reject loading into occupied location B2
        occ_res = self.client.post(
            reverse("pallet-load"),
            {
                "pallet_number": "PLT-2003",
                "barcode": "BC-2003",
                "item_name": "Controllers",
                "quantity": 5,
                "location_code": "B2",
            },
            format="json",
        )
        self.assertEqual(occ_res.status_code, status.HTTP_409_CONFLICT)

        # Auditor cannot unload
        self._auth_as(self.auditor)
        auditor_unload = self.client.post(
            reverse("location-unload", kwargs={"code": "B2"}),
            {},
            format="json",
        )
        self.assertEqual(auditor_unload.status_code, status.HTTP_403_FORBIDDEN)

        # Dashboard reflects active pallet & history
        dash_res = self.client.get(reverse("dashboard-stats"))
        self.assertEqual(dash_res.status_code, status.HTTP_200_OK)
        self.assertEqual(dash_res.data["total_occupied_locations"], 1)
        self.assertEqual(dash_res.data["total_free_locations"], 23)
        self.assertEqual(dash_res.data["total_pallets_in_warehouse"], 1)
        self.assertEqual(dash_res.data["total_units_in_warehouse"], 15)
        self.assertGreaterEqual(len(dash_res.data["recent_activities"]), 1)
        self.assertGreaterEqual(len(dash_res.data["history"]), 1)

        # Technician unloads B2
        self._auth_as(self.tech)
        unload_res = self.client.post(
            reverse("location-unload", kwargs={"code": "B2"}),
            {"notes": "Shipped order #42"},
            format="json",
        )
        self.assertEqual(unload_res.status_code, status.HTTP_200_OK)
        self.assertEqual(unload_res.data["location"]["status"], LocationStatus.EMPTY)
        self.assertIsNone(unload_res.data["location"]["active_pallet"])
        self.assertEqual(unload_res.data["summary"]["occupied_count"], 0)
        self.assertEqual(Pallet.objects.filter(is_active=True).count(), 0)
        self.assertEqual(WarehouseTransaction.objects.count(), 2)

        # Unloading already-empty B2 rejected cleanly
        second_unload = self.client.post(
            reverse("location-unload", kwargs={"code": "B2"}),
            {},
            format="json",
        )
        self.assertEqual(second_unload.status_code, status.HTTP_409_CONFLICT)

        # Unloading A1 rejected
        a1_unload = self.client.post(
            reverse("location-unload", kwargs={"code": "A1"}),
            {},
            format="json",
        )
        self.assertEqual(a1_unload.status_code, status.HTTP_400_BAD_REQUEST)
