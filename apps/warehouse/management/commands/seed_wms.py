from datetime import timedelta
from decimal import Decimal
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User, UserRole
from apps.shuttle.models import Shuttle, ShuttleStatus
from apps.warehouse.constants import HISTORY_CALCULATION_METHOD, TOTAL_STORAGE_LOCATIONS
from apps.warehouse.models import (
    LocationStatus,
    OccupancyHistory,
    Pallet,
    TransactionAction,
    WarehouseLocation,
    WarehouseTransaction,
)
from apps.warehouse.services import (
    ensure_warehouse_grid_initialized,
    sync_today_occupancy_snapshot,
)


class Command(BaseCommand):
    help = "Idempotently seed WMS roles, 5x5 grid, sample pallets, shuttles, and 7-day occupancy history."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset-passwords",
            action="store_true",
            help="Update existing demo user passwords from environment variables.",
        )

    def _require_env(self, var_name: str) -> str:
        val = os.getenv(var_name, "").strip()
        if not val:
            raise CommandError(
                f"Environment variable '{var_name}' must be set before running seed_wms."
            )
        return val

    def _upsert_demo_user(
        self,
        *,
        username: str,
        email: str,
        full_name: str,
        role: str,
        password: str,
        reset_passwords: bool,
    ) -> User:
        user, created = User.objects.get_or_create(
            username=username,
            defaults={
                "email": email,
                "full_name": full_name,
                "role": role,
                "is_active": True,
                "is_staff": role == UserRole.ADMIN,
                "is_superuser": role == UserRole.ADMIN,
            },
        )
        if created:
            user.set_password(password)
            user.save()
            self.stdout.write(self.style.SUCCESS(f"Created {role} user: {username}"))
        else:
            changed_fields = []
            if user.role != role:
                user.role = role
                changed_fields.append("role")
            if not user.is_active:
                user.is_active = True
                changed_fields.append("is_active")
            if email and user.email != email:
                user.email = email
                changed_fields.append("email")
            if full_name and user.full_name != full_name:
                user.full_name = full_name
                changed_fields.append("full_name")
            if reset_passwords:
                user.set_password(password)
                changed_fields.append("password")
            if changed_fields:
                user.save()
            self.stdout.write(f"Verified {role} user: {username}")
        return user

    @transaction.atomic
    def handle(self, *args, **options):
        reset_passwords = bool(options.get("reset_passwords"))

        admin_pass = self._require_env("SEED_ADMIN_PASSWORD")
        tech_pass = self._require_env("SEED_TECH_PASSWORD")
        auditor_pass = self._require_env("SEED_AUDITOR_PASSWORD")

        admin_user = self._upsert_demo_user(
            username=os.getenv("SEED_ADMIN_USERNAME", "admin").strip(),
            email=os.getenv("SEED_ADMIN_EMAIL", "admin@wms-demo.local").strip(),
            full_name="Warehouse Admin",
            role=UserRole.ADMIN,
            password=admin_pass,
            reset_passwords=reset_passwords,
        )
        tech_user = self._upsert_demo_user(
            username=os.getenv("SEED_TECH_USERNAME", "technician").strip(),
            email=os.getenv("SEED_TECH_EMAIL", "tech@wms-demo.local").strip(),
            full_name="Floor Technician",
            role=UserRole.TECHNICIAN,
            password=tech_pass,
            reset_passwords=reset_passwords,
        )
        self._upsert_demo_user(
            username=os.getenv("SEED_AUDITOR_USERNAME", "auditor").strip(),
            email=os.getenv("SEED_AUDITOR_EMAIL", "auditor@wms-demo.local").strip(),
            full_name="Operations Auditor",
            role=UserRole.AUDITOR,
            password=auditor_pass,
            reset_passwords=reset_passwords,
        )

        ensure_warehouse_grid_initialized()

        # Seed shuttles idempotently
        Shuttle.objects.get_or_create(
            shuttle_id="SH-01",
            defaults={
                "name": "Aisle Shuttle Alpha",
                "status": ShuttleStatus.ACTIVE,
                "battery_percentage": 86,
                "current_location": "B2",
            },
        )
        Shuttle.objects.get_or_create(
            shuttle_id="SH-02",
            defaults={
                "name": "Reserve Shuttle Beta",
                "status": ShuttleStatus.CHARGING,
                "battery_percentage": 64,
                "current_location": "A1",
            },
        )

        now = timezone.now()
        today = timezone.localdate()

        # Seed active demo pallets and realistic historical transactions only on a clean warehouse
        if not Pallet.objects.exists() and not WarehouseTransaction.objects.exists():
            sample_pallets = [
                ("PLT-1001", "890100100101", "Industrial Servo Motors", 24, "A2", 5, tech_user),
                ("PLT-1002", "890100100102", "Precision Linear Rails", 40, "B1", 4, tech_user),
                ("PLT-1003", "890100100103", "PLC Control Cabinets", 12, "B3", 3, admin_user),
                ("PLT-1004", "890100100104", "Lithium Battery Modules", 30, "C2", 2, tech_user),
                ("PLT-1005", "890100100105", "Stainless Conveyor Rollers", 60, "C4", 2, tech_user),
                ("PLT-1006", "890100100106", "Optical Barcode Scanners", 18, "D1", 1, admin_user),
                ("PLT-1007", "890100100107", "Hydraulic Valve Assemblies", 16, "D5", 1, tech_user),
                ("PLT-1008", "890100100108", "Heavy Duty Packaging Film", 48, "E3", 0, tech_user),
            ]

            for p_num, barcode, item, qty, code, days_ago, actor in sample_pallets:
                loc = WarehouseLocation.objects.get(code=code)
                ts = now - timedelta(days=days_ago, hours=2)
                pallet = Pallet.objects.create(
                    pallet_number=p_num,
                    barcode=barcode,
                    item_name=item,
                    quantity=qty,
                    location=loc,
                    is_active=True,
                    notes="Initial inventory batch",
                    loaded_by=actor,
                    loaded_by_username=actor.username,
                    loaded_at=ts,
                )
                loc.status = LocationStatus.OCCUPIED
                loc.save(update_fields=["status", "updated_at"])

                WarehouseTransaction.objects.create(
                    action=TransactionAction.LOAD,
                    pallet=pallet,
                    pallet_number=p_num,
                    barcode=barcode,
                    item_name=item,
                    quantity=qty,
                    location=loc,
                    location_code=code,
                    performed_by=actor,
                    performed_by_username=actor.username,
                    notes="Initial inventory batch",
                    created_at=ts,
                )

            # Historical unloaded pallets for realistic transaction & occupancy narrative
            historical_unloads = [
                ("PLT-0991", "890100100091", "Aluminum Extrusion Profiles", 35, "A3", 6, 4, tech_user),
                ("PLT-0992", "890100100092", "Pneumatic Actuators", 22, "E2", 5, 3, tech_user),
                ("PLT-0993", "890100100093", "Safety Light Curtains", 14, "D3", 4, 1, admin_user),
            ]
            for p_num, barcode, item, qty, code, load_days_ago, unload_days_ago, actor in historical_unloads:
                loc = WarehouseLocation.objects.get(code=code)
                load_ts = now - timedelta(days=load_days_ago, hours=4)
                unload_ts = now - timedelta(days=unload_days_ago, hours=1)
                pallet = Pallet.objects.create(
                    pallet_number=p_num,
                    barcode=barcode,
                    item_name=item,
                    quantity=qty,
                    location=None,
                    is_active=False,
                    notes="Dispatched outbound",
                    loaded_by=actor,
                    loaded_by_username=actor.username,
                    loaded_at=load_ts,
                    unloaded_by=actor,
                    unloaded_by_username=actor.username,
                    unloaded_at=unload_ts,
                )
                WarehouseTransaction.objects.create(
                    action=TransactionAction.LOAD,
                    pallet=pallet,
                    pallet_number=p_num,
                    barcode=barcode,
                    item_name=item,
                    quantity=qty,
                    location=loc,
                    location_code=code,
                    performed_by=actor,
                    performed_by_username=actor.username,
                    notes="Inbound receiving",
                    created_at=load_ts,
                )
                WarehouseTransaction.objects.create(
                    action=TransactionAction.UNLOAD,
                    pallet=pallet,
                    pallet_number=p_num,
                    barcode=barcode,
                    item_name=item,
                    quantity=qty,
                    location=loc,
                    location_code=code,
                    performed_by=actor,
                    performed_by_username=actor.username,
                    notes="Dispatched outbound via A1",
                    created_at=unload_ts,
                )

            self.stdout.write(self.style.SUCCESS("Seeded sample pallets and transaction history."))

        # Seed deterministic 7-day occupancy history (D-6 .. D-1) and sync today (D-0)
        # Daily figures reflect realistic load/unload fluctuation across 24 storage bays.
        historical_pattern = [
            (6, 5, 2, 0),
            (5, 6, 2, 1),
            (4, 8, 3, 1),
            (3, 7, 1, 2),
            (2, 9, 3, 1),
            (1, 7, 1, 3),
        ]
        for days_ago, occupied, loads, unloads in historical_pattern:
            target_date = today - timedelta(days=days_ago)
            free = TOTAL_STORAGE_LOCATIONS - occupied
            pct = (Decimal(occupied) * Decimal(100) / Decimal(TOTAL_STORAGE_LOCATIONS)).quantize(
                Decimal("0.01")
            )
            OccupancyHistory.objects.get_or_create(
                date=target_date,
                defaults={
                    "total_storage_locations": TOTAL_STORAGE_LOCATIONS,
                    "occupied_count": occupied,
                    "free_count": free,
                    "occupancy_percentage": pct,
                    "loads_count": loads,
                    "unloads_count": unloads,
                    "calculation_method": HISTORY_CALCULATION_METHOD,
                },
            )

        today_snapshot = sync_today_occupancy_snapshot()
        if today_snapshot.loads_count == 0 and Pallet.objects.filter(is_active=True, loaded_at__date=today).exists():
            today_snapshot.loads_count = Pallet.objects.filter(is_active=True, loaded_at__date=today).count()
            today_snapshot.save(update_fields=["loads_count", "updated_at"])

        self.stdout.write(self.style.SUCCESS("WMS database seeding complete."))
