from rest_framework import serializers

from apps.warehouse.constants import TRANSFER_POINT_CODE, VALID_LOCATION_CODES
from apps.warehouse.models import (
    OccupancyHistory,
    Pallet,
    WarehouseLocation,
    WarehouseTransaction,
)


class PalletSerializer(serializers.ModelSerializer):
    """Serializer for pallet records."""

    location_code = serializers.SerializerMethodField()

    class Meta:
        model = Pallet
        fields = [
            "id",
            "pallet_number",
            "barcode",
            "item_name",
            "quantity",
            "location_code",
            "is_active",
            "notes",
            "loaded_by_username",
            "loaded_at",
            "unloaded_by_username",
            "unloaded_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_location_code(self, obj: Pallet):
        return obj.location.code if obj.location else None


class WarehouseLocationSerializer(serializers.ModelSerializer):
    """Serializer for each 5x5 grid cell including its active pallet if occupied."""

    active_pallet = serializers.SerializerMethodField()

    class Meta:
        model = WarehouseLocation
        fields = [
            "id",
            "code",
            "column",
            "row",
            "location_type",
            "status",
            "active_pallet",
            "updated_at",
        ]
        read_only_fields = fields

    def get_active_pallet(self, obj: WarehouseLocation):
        active_list = getattr(obj, "active_pallets", None)
        if active_list is not None:
            pallet = active_list[0] if active_list else None
        else:
            pallet = obj.pallets.filter(is_active=True).first()
        return PalletSerializer(pallet).data if pallet else None


class StrictPositiveIntegerField(serializers.IntegerField):
    """IntegerField that rejects booleans and floats instead of coercing them."""

    def to_internal_value(self, data):
        if isinstance(data, (bool, float)):
            raise serializers.ValidationError("Quantity must be a positive whole integer.")
        return super().to_internal_value(data)


class LoadPalletInputSerializer(serializers.Serializer):
    """Validated input schema for loading a pallet into a storage bay."""

    pallet_number = serializers.CharField(max_length=64, trim_whitespace=True)
    barcode = serializers.CharField(max_length=64, trim_whitespace=True)
    item_name = serializers.CharField(max_length=160, trim_whitespace=True)
    quantity = StrictPositiveIntegerField(min_value=1, max_value=1_000_000)
    location_code = serializers.CharField(max_length=4, trim_whitespace=True)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=500, default="")

    def validate_pallet_number(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Pallet number is required.")
        return cleaned

    def validate_barcode(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Barcode is required.")
        return cleaned

    def validate_item_name(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Item or product name is required.")
        return cleaned

    def validate_quantity(self, value) -> int:
        if isinstance(value, bool) or value <= 0:
            raise serializers.ValidationError("Quantity must be a positive integer.")
        return int(value)

    def validate_location_code(self, value: str) -> str:
        cleaned = value.strip().upper()
        if cleaned not in VALID_LOCATION_CODES:
            raise serializers.ValidationError(
                f"Location '{cleaned}' is invalid. Choose a bay between A1 and E5."
            )
        if cleaned == TRANSFER_POINT_CODE:
            raise serializers.ValidationError(
                "Location A1 is the Transfer Point and cannot be used for pallet storage."
            )
        return cleaned


class UnloadPalletInputSerializer(serializers.Serializer):
    """Optional notes when unloading a pallet."""

    notes = serializers.CharField(required=False, allow_blank=True, max_length=500, default="")


class WarehouseTransactionSerializer(serializers.ModelSerializer):
    """Serializer for pallet load/unload transaction audit log."""

    class Meta:
        model = WarehouseTransaction
        fields = [
            "id",
            "action",
            "pallet_number",
            "barcode",
            "item_name",
            "quantity",
            "location_code",
            "performed_by_username",
            "notes",
            "created_at",
        ]
        read_only_fields = fields


class OccupancyHistorySerializer(serializers.ModelSerializer):
    """Serializer for daily occupancy and free-capacity trend points."""

    occupancy_percentage = serializers.FloatField()

    class Meta:
        model = OccupancyHistory
        fields = [
            "date",
            "total_storage_locations",
            "occupied_count",
            "free_count",
            "occupancy_percentage",
            "loads_count",
            "unloads_count",
            "calculation_method",
            "updated_at",
        ]
        read_only_fields = fields
