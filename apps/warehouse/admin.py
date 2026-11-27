from django.contrib import admin

from apps.warehouse.models import (
    OccupancyHistory,
    Pallet,
    WarehouseLocation,
    WarehouseTransaction,
)


@admin.register(WarehouseLocation)
class WarehouseLocationAdmin(admin.ModelAdmin):
    list_display = ("code", "column", "row", "location_type", "status", "updated_at")
    list_filter = ("location_type", "status")


@admin.register(Pallet)
class PalletAdmin(admin.ModelAdmin):
    list_display = ("pallet_number", "barcode", "item_name", "quantity", "location", "is_active", "loaded_at")
    list_filter = ("is_active",)
    search_fields = ("pallet_number", "barcode", "item_name")


@admin.register(WarehouseTransaction)
class WarehouseTransactionAdmin(admin.ModelAdmin):
    list_display = ("action", "pallet_number", "location_code", "quantity", "performed_by_username", "created_at")
    list_filter = ("action",)
    search_fields = ("pallet_number", "barcode", "location_code", "performed_by_username")


@admin.register(OccupancyHistory)
class OccupancyHistoryAdmin(admin.ModelAdmin):
    list_display = ("date", "occupied_count", "free_count", "occupancy_percentage", "loads_count", "unloads_count")
