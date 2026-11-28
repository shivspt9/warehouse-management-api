from decimal import Decimal, ROUND_HALF_UP

from django.db import IntegrityError, OperationalError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, NotFound, ValidationError

from apps.warehouse.constants import (
    GRID_COLUMNS,
    GRID_ROWS,
    HISTORY_CALCULATION_METHOD,
    TOTAL_STORAGE_LOCATIONS,
    TRANSFER_POINT_CODE,
)
from apps.warehouse.models import (
    LocationStatus,
    LocationType,
    OccupancyHistory,
    Pallet,
    TransactionAction,
    WarehouseLocation,
    WarehouseTransaction,
)


class ConflictError(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Operation conflicted with the current warehouse state."
    default_code = "conflict"


def _compute_occupancy_percentage(occupied_count: int) -> Decimal:
    pct = (Decimal(occupied_count) * Decimal(100)) / Decimal(TOTAL_STORAGE_LOCATIONS)
    return pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def ensure_warehouse_grid_initialized() -> None:
    """Create the 5x5 warehouse grid (A1 Transfer Point + 24 storage bays) if missing."""
    if WarehouseLocation.objects.count() == len(GRID_COLUMNS) * len(GRID_ROWS):
        return

    with transaction.atomic():
        for row in GRID_ROWS:
            for col in GRID_COLUMNS:
                code = f"{col}{row}"
                is_transfer = code == TRANSFER_POINT_CODE
                WarehouseLocation.objects.get_or_create(
                    code=code,
                    defaults={
                        "column": col,
                        "row": row,
                        "location_type": (
                            LocationType.TRANSFER_POINT if is_transfer else LocationType.STORAGE
                        ),
                        "status": (
                            LocationStatus.TRANSFER if is_transfer else LocationStatus.EMPTY
                        ),
                    },
                )


def sync_today_occupancy_snapshot(
    *,
    increment_load: bool = False,
    increment_unload: bool = False,
) -> OccupancyHistory:
    """Keep today's OccupancyHistory row aligned with active storage occupancy."""
    today = timezone.localdate()
    occupied_count = Pallet.objects.filter(
        is_active=True,
        location__location_type=LocationType.STORAGE,
    ).count()
    free_count = max(0, TOTAL_STORAGE_LOCATIONS - occupied_count)
    pct = _compute_occupancy_percentage(occupied_count)

    snapshot, _ = OccupancyHistory.objects.get_or_create(
        date=today,
        defaults={
            "total_storage_locations": TOTAL_STORAGE_LOCATIONS,
            "occupied_count": occupied_count,
            "free_count": free_count,
            "occupancy_percentage": pct,
            "loads_count": 0,
            "unloads_count": 0,
            "calculation_method": HISTORY_CALCULATION_METHOD,
        },
    )

    snapshot.total_storage_locations = TOTAL_STORAGE_LOCATIONS
    snapshot.occupied_count = occupied_count
    snapshot.free_count = free_count
    snapshot.occupancy_percentage = pct
    snapshot.calculation_method = HISTORY_CALCULATION_METHOD
    if increment_load:
        snapshot.loads_count += 1
    if increment_unload:
        snapshot.unloads_count += 1
    snapshot.save()
    return snapshot


def load_pallet(
    *,
    pallet_number: str,
    barcode: str,
    item_name: str,
    quantity: int,
    location_code: str,
    user,
    notes: str = "",
) -> tuple[Pallet, WarehouseLocation, WarehouseTransaction]:
    """Atomically validate, load a pallet into storage, and log the transaction."""
    ensure_warehouse_grid_initialized()

    clean_code = location_code.strip().upper()
    if clean_code == TRANSFER_POINT_CODE:
        raise ValidationError(
            {
                "location_code": (
                    "Location A1 is the Transfer Point and cannot be used for pallet storage."
                )
            }
        )

    try:
        with transaction.atomic():
            location = (
                WarehouseLocation.objects.select_for_update()
                .filter(code=clean_code)
                .first()
            )
            if location is None:
                raise ValidationError(
                    {"location_code": f"Invalid warehouse location '{clean_code}'. Valid range is A1-E5."}
                )

            if location.location_type == LocationType.TRANSFER_POINT:
                raise ValidationError(
                    {
                        "location_code": (
                            "Location A1 is the Transfer Point and cannot be used for pallet storage."
                        )
                    }
                )

            if location.status == LocationStatus.OCCUPIED or Pallet.objects.filter(
                location=location, is_active=True
            ).exists():
                raise ConflictError(
                    detail=f"Location {clean_code} is already occupied by another pallet."
                )

            if Pallet.objects.filter(pallet_number__iexact=pallet_number, is_active=True).exists():
                raise ConflictError(
                    detail=f"Pallet number '{pallet_number}' is already active in the warehouse."
                )

            if Pallet.objects.filter(barcode__iexact=barcode, is_active=True).exists():
                raise ConflictError(
                    detail=f"Barcode '{barcode}' is already assigned to an active pallet."
                )

            now = timezone.now()
            pallet = Pallet.objects.create(
                pallet_number=pallet_number,
                barcode=barcode,
                item_name=item_name,
                quantity=quantity,
                location=location,
                is_active=True,
                notes=notes,
                loaded_by=user,
                loaded_by_username=user.username,
                loaded_at=now,
            )

            location.status = LocationStatus.OCCUPIED
            location.save(update_fields=["status", "updated_at"])

            tx = WarehouseTransaction.objects.create(
                action=TransactionAction.LOAD,
                pallet=pallet,
                pallet_number=pallet.pallet_number,
                barcode=pallet.barcode,
                item_name=pallet.item_name,
                quantity=pallet.quantity,
                location=location,
                location_code=location.code,
                performed_by=user,
                performed_by_username=user.username,
                notes=notes,
                created_at=now,
            )

            sync_today_occupancy_snapshot(increment_load=True)
            return pallet, location, tx
    except IntegrityError as exc:
        msg = str(exc).lower()
        if "pallet_number" in msg:
            raise ConflictError(
                detail=f"Pallet number '{pallet_number}' is already active in the warehouse."
            ) from exc
        if "barcode" in msg:
            raise ConflictError(
                detail=f"Barcode '{barcode}' is already assigned to an active pallet."
            ) from exc
        if "location" in msg:
            raise ConflictError(
                detail=f"Location {clean_code} is already occupied by another pallet."
            ) from exc
        raise ConflictError(
            detail="Concurrent modification detected while loading pallet. Please retry."
        ) from exc
    except OperationalError as exc:
        raise ConflictError(
            detail="Warehouse bay is busy with a concurrent operation. Please retry."
        ) from exc


def unload_pallet_at_location(
    *,
    location_code: str,
    user,
    notes: str = "",
) -> tuple[Pallet, WarehouseLocation, WarehouseTransaction]:
    """Atomically unload the active pallet from a storage bay and record history."""
    ensure_warehouse_grid_initialized()
    clean_code = location_code.strip().upper()

    try:
        with transaction.atomic():
            location = (
                WarehouseLocation.objects.select_for_update()
                .filter(code=clean_code)
                .first()
            )
            if location is None:
                raise NotFound(detail=f"Warehouse location '{clean_code}' does not exist.")

            if location.location_type == LocationType.TRANSFER_POINT:
                raise ValidationError(
                    {
                        "location_code": (
                            "Location A1 is a transient transfer point and does not hold stored pallets."
                        )
                    }
                )

            pallet = (
                Pallet.objects.select_for_update()
                .filter(location=location, is_active=True)
                .first()
            )
            if pallet is None or location.status != LocationStatus.OCCUPIED:
                raise ConflictError(detail=f"Location {clean_code} is currently empty.")

            now = timezone.now()
            pallet.is_active = False
            pallet.location = None
            pallet.unloaded_by = user
            pallet.unloaded_by_username = user.username
            pallet.unloaded_at = now
            pallet.save(
                update_fields=[
                    "is_active",
                    "location",
                    "unloaded_by",
                    "unloaded_by_username",
                    "unloaded_at",
                    "updated_at",
                ]
            )

            location.status = LocationStatus.EMPTY
            location.save(update_fields=["status", "updated_at"])

            tx = WarehouseTransaction.objects.create(
                action=TransactionAction.UNLOAD,
                pallet=pallet,
                pallet_number=pallet.pallet_number,
                barcode=pallet.barcode,
                item_name=pallet.item_name,
                quantity=pallet.quantity,
                location=location,
                location_code=location.code,
                performed_by=user,
                performed_by_username=user.username,
                notes=notes,
                created_at=now,
            )

            sync_today_occupancy_snapshot(increment_unload=True)
            return pallet, location, tx
    except OperationalError as exc:
        raise ConflictError(
            detail="Warehouse bay is busy with a concurrent operation. Please retry."
        ) from exc


def get_warehouse_summary() -> dict:
    """Compute live warehouse capacity and occupancy statistics."""
    ensure_warehouse_grid_initialized()
    occupied_count = WarehouseLocation.objects.filter(
        location_type=LocationType.STORAGE,
        status=LocationStatus.OCCUPIED,
    ).count()
    free_count = max(0, TOTAL_STORAGE_LOCATIONS - occupied_count)
    pct = float(_compute_occupancy_percentage(occupied_count))
    return {
        "total_locations": len(GRID_COLUMNS) * len(GRID_ROWS),
        "total_storage_locations": TOTAL_STORAGE_LOCATIONS,
        "occupied_count": occupied_count,
        "free_count": free_count,
        "occupancy_percentage": pct,
    }
