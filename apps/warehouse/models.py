from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class LocationType(models.TextChoices):
    TRANSFER_POINT = "TRANSFER_POINT", "Transfer Point"
    STORAGE = "STORAGE", "Storage"


class LocationStatus(models.TextChoices):
    TRANSFER = "TRANSFER", "Transfer Point"
    EMPTY = "EMPTY", "Empty"
    OCCUPIED = "OCCUPIED", "Occupied"


class WarehouseLocation(models.Model):
    """Represents one cell in the 5x5 warehouse grid (A1 Transfer Point + 24 storage bays)."""

    code = models.CharField(max_length=4, unique=True, db_index=True)
    column = models.CharField(max_length=1)
    row = models.PositiveSmallIntegerField()
    location_type = models.CharField(
        max_length=20,
        choices=LocationType.choices,
        default=LocationType.STORAGE,
    )
    status = models.CharField(
        max_length=20,
        choices=LocationStatus.choices,
        default=LocationStatus.EMPTY,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["row", "column"]
        indexes = [
            models.Index(fields=["row", "column"]),
        ]

    def __str__(self) -> str:
        return f"{self.code} ({self.status})"


class Pallet(models.Model):
    """Represents a pallet stored in a warehouse location (or historically unloaded)."""

    pallet_number = models.CharField(max_length=64, db_index=True)
    barcode = models.CharField(max_length=64, db_index=True)
    item_name = models.CharField(max_length=160)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.PROTECT,
        related_name="pallets",
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True, db_index=True)
    notes = models.TextField(blank=True)

    loaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="loaded_pallets",
    )
    loaded_by_username = models.CharField(max_length=150, blank=True)
    loaded_at = models.DateTimeField(default=timezone.now)

    unloaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="unloaded_pallets",
    )
    unloaded_by_username = models.CharField(max_length=150, blank=True)
    unloaded_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-loaded_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["pallet_number"],
                condition=Q(is_active=True),
                name="uniq_active_pallet_number",
            ),
            models.UniqueConstraint(
                fields=["barcode"],
                condition=Q(is_active=True),
                name="uniq_active_barcode",
            ),
            models.UniqueConstraint(
                fields=["location"],
                condition=Q(is_active=True, location__isnull=False),
                name="uniq_active_pallet_per_location",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=1),
                name="chk_pallet_quantity_positive",
            ),
        ]
        indexes = [
            models.Index(fields=["is_active", "location"]),
        ]

    def __str__(self) -> str:
        loc = self.location.code if self.location else "UNLOADED"
        return f"{self.pallet_number} [{loc}]"


class TransactionAction(models.TextChoices):
    LOAD = "LOAD", "Load"
    UNLOAD = "UNLOAD", "Unload"


class WarehouseTransaction(models.Model):
    """Immutable audit log of all pallet load and unload operations."""

    action = models.CharField(
        max_length=10,
        choices=TransactionAction.choices,
        db_index=True,
    )
    pallet = models.ForeignKey(
        Pallet,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transactions",
    )
    pallet_number = models.CharField(max_length=64, db_index=True)
    barcode = models.CharField(max_length=64)
    item_name = models.CharField(max_length=160)
    quantity = models.PositiveIntegerField()
    location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.PROTECT,
        related_name="transactions",
    )
    location_code = models.CharField(max_length=4, db_index=True)
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="warehouse_transactions",
    )
    performed_by_username = models.CharField(max_length=150, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.action} {self.pallet_number} @ {self.location_code}"


class OccupancyHistory(models.Model):
    """Daily occupancy and free-capacity snapshot for dashboard trend analytics."""

    date = models.DateField(unique=True, db_index=True)
    total_storage_locations = models.PositiveSmallIntegerField(default=24)
    occupied_count = models.PositiveSmallIntegerField()
    free_count = models.PositiveSmallIntegerField()
    occupancy_percentage = models.DecimalField(max_digits=5, decimal_places=2)
    loads_count = models.PositiveIntegerField(default=0)
    unloads_count = models.PositiveIntegerField(default=0)
    calculation_method = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["date"]
        verbose_name_plural = "Occupancy histories"

    def __str__(self) -> str:
        return f"{self.date}: {self.occupied_count}/{self.total_storage_locations} ({self.occupancy_percentage}%)"
