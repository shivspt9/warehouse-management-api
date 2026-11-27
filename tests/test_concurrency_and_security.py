from concurrent.futures import ThreadPoolExecutor
import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connections
from django.test import TransactionTestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import UserRole
from apps.warehouse.models import LocationStatus, OccupancyHistory, Pallet, WarehouseLocation, WarehouseTransaction
from apps.warehouse.services import ConflictError, ensure_warehouse_grid_initialized, load_pallet

User = get_user_model()


class WarehouseEdgeCasesAndSecurityTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="edge_admin",
            role=UserRole.ADMIN,
            password="EdgeAdmin#Pass2026!",
        )
        self.tech = User.objects.create_user(
            username="edge_tech",
            role=UserRole.TECHNICIAN,
            password="EdgeTech#Pass2026!",
        )

    def test_malformed_json_and_invalid_types_return_400_not_500(self):
        self.client.force_authenticate(user=self.tech)

        # Malformed JSON
        bad_json = self.client.post(
            reverse("pallet-load"),
            data='{"pallet_number": "PLT-BAD"',
            content_type="application/json",
        )
        self.assertEqual(bad_json.status_code, status.HTTP_400_BAD_REQUEST)

        # Boolean quantity must be rejected
        bool_qty = self.client.post(
            reverse("pallet-load"),
            {
                "pallet_number": "PLT-BOOL",
                "barcode": "BC-BOOL",
                "item_name": "Bolts",
                "quantity": True,
                "location_code": "B2",
            },
            format="json",
        )
        self.assertEqual(bool_qty.status_code, status.HTTP_400_BAD_REQUEST)

        # Float quantity must be rejected
        float_qty = self.client.post(
            reverse("pallet-load"),
            {
                "pallet_number": "PLT-FLT",
                "barcode": "BC-FLT",
                "item_name": "Bolts",
                "quantity": 12.5,
                "location_code": "B2",
            },
            format="json",
        )
        self.assertEqual(float_qty.status_code, status.HTTP_400_BAD_REQUEST)

        # Negative quantity must be rejected
        neg_qty = self.client.post(
            reverse("pallet-load"),
            {
                "pallet_number": "PLT-NEG",
                "barcode": "BC-NEG",
                "item_name": "Bolts",
                "quantity": -4,
                "location_code": "B2",
            },
            format="json",
        )
        self.assertEqual(neg_qty.status_code, status.HTTP_400_BAD_REQUEST)

        # Blank/whitespace required fields & invalid location
        blank_fields = self.client.post(
            reverse("pallet-load"),
            {
                "pallet_number": "   ",
                "barcode": "",
                "item_name": "   ",
                "quantity": 5,
                "location_code": "Z9",
            },
            format="json",
        )
        self.assertEqual(blank_fields.status_code, status.HTTP_400_BAD_REQUEST)

        # Nonexistent location detail returns 404
        not_found = self.client.get(reverse("location-detail", kwargs={"code": "Z9"}))
        self.assertEqual(not_found.status_code, status.HTTP_404_NOT_FOUND)

        # Malformed logout refresh type returns 400 cleanly
        bad_logout = self.client.post(
            reverse("auth-logout"),
            {"refresh": ["not-a-string"]},
            format="json",
        )
        self.assertEqual(bad_logout.status_code, status.HTTP_400_BAD_REQUEST)

        # Failed operations leave database untouched
        self.assertEqual(Pallet.objects.count(), 0)
        self.assertEqual(WarehouseTransaction.objects.count(), 0)

    def test_seed_preserves_existing_non_demo_data(self):
        ensure_warehouse_grid_initialized()
        load_pallet(
            pallet_number="PLT-CUSTOM-1",
            barcode="BC-CUSTOM-1",
            item_name="Custom Non-Demo Cargo",
            quantity=7,
            location_code="D4",
            user=self.tech,
        )
        env_vars = {
            "SEED_ADMIN_USERNAME": "seed_admin_2",
            "SEED_ADMIN_EMAIL": "seed_admin_2@example.com",
            "SEED_ADMIN_PASSWORD": "SeedAdmin#Pass2026!",
            "SEED_TECH_USERNAME": "seed_tech_2",
            "SEED_TECH_EMAIL": "seed_tech_2@example.com",
            "SEED_TECH_PASSWORD": "SeedTech#Pass2026!",
            "SEED_AUDITOR_USERNAME": "seed_auditor_2",
            "SEED_AUDITOR_EMAIL": "seed_auditor_2@example.com",
            "SEED_AUDITOR_PASSWORD": "SeedAudit#Pass2026!",
        }
        with patch.dict(os.environ, env_vars, clear=False):
            call_command("seed_wms")

        self.assertTrue(User.objects.filter(username="edge_tech").exists())
        self.assertTrue(Pallet.objects.filter(pallet_number="PLT-CUSTOM-1", is_active=True).exists())
        self.assertEqual(OccupancyHistory.objects.count(), 7)


class ConcurrentWarehouseLoadTests(TransactionTestCase):
    def test_simultaneous_load_into_same_bay_allows_only_one(self):
        tech = User.objects.create_user(
            username="conc_tech",
            role=UserRole.TECHNICIAN,
            password="ConcTech#Pass2026!",
        )
        ensure_warehouse_grid_initialized()

        def attempt_load(idx: int):
            try:
                load_pallet(
                    pallet_number=f"PLT-CONC-{idx}",
                    barcode=f"BC-CONC-{idx}",
                    item_name="Concurrent Test Cargo",
                    quantity=10,
                    location_code="E4",
                    user=tech,
                )
                return "OK"
            except ConflictError:
                return "CONFLICT"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt_load, [1, 2]))

        self.assertEqual(sorted(results), ["CONFLICT", "OK"])
        self.assertEqual(Pallet.objects.filter(location__code="E4", is_active=True).count(), 1)
        self.assertEqual(WarehouseLocation.objects.get(code="E4").status, LocationStatus.OCCUPIED)
