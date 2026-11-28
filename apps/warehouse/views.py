from datetime import timedelta

from django.db.models import Prefetch, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsAdminOrTechnician, IsAuthenticatedActiveUser
from apps.warehouse.constants import HISTORY_CALCULATION_METHOD, TOTAL_STORAGE_LOCATIONS
from apps.warehouse.models import (
    OccupancyHistory,
    Pallet,
    WarehouseLocation,
    WarehouseTransaction,
)
from apps.warehouse.serializers import (
    LoadPalletInputSerializer,
    OccupancyHistorySerializer,
    PalletSerializer,
    UnloadPalletInputSerializer,
    WarehouseLocationSerializer,
    WarehouseTransactionSerializer,
)
from apps.warehouse.services import (
    ensure_warehouse_grid_initialized,
    get_warehouse_summary,
    load_pallet,
    sync_today_occupancy_snapshot,
    unload_pallet_at_location,
)


def _location_queryset():
    return WarehouseLocation.objects.prefetch_related(
        Prefetch(
            "pallets",
            queryset=Pallet.objects.filter(is_active=True),
            to_attr="active_pallets",
        )
    ).order_by("row", "column")


class WarehouseLocationListView(APIView):
    """Return all 25 warehouse grid cells (A1-E5) with live summary metrics."""

    permission_classes = [IsAuthenticatedActiveUser]

    def get(self, request):
        ensure_warehouse_grid_initialized()
        locations = _location_queryset()
        summary = get_warehouse_summary()
        return Response(
            {
                "summary": summary,
                "locations": WarehouseLocationSerializer(locations, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


class WarehouseLocationDetailView(APIView):
    """Return details for a single warehouse grid cell by code (e.g. B2)."""

    permission_classes = [IsAuthenticatedActiveUser]

    def get(self, request, code: str):
        ensure_warehouse_grid_initialized()
        clean_code = code.strip().upper()
        location = _location_queryset().filter(code=clean_code).first()
        if location is None:
            raise NotFound(detail=f"Warehouse location '{clean_code}' does not exist.")
        return Response(WarehouseLocationSerializer(location).data, status=status.HTTP_200_OK)


class PalletListView(APIView):
    """List pallets (defaults to active warehouse stock; supports ?status=active|unloaded|all)."""

    permission_classes = [IsAuthenticatedActiveUser]

    def get(self, request):
        stock_filter = request.query_params.get("status", "active").strip().lower()
        qs = Pallet.objects.select_related("location").order_by("-loaded_at")
        if stock_filter == "active":
            qs = qs.filter(is_active=True)
        elif stock_filter == "unloaded":
            qs = qs.filter(is_active=False)
        return Response(PalletSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class LoadPalletView(APIView):
    """Load a pallet into an empty storage location (ADMIN and TECHNICIAN only)."""

    permission_classes = [IsAdminOrTechnician]

    def post(self, request):
        serializer = LoadPalletInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        pallet, location, tx = load_pallet(
            pallet_number=data["pallet_number"],
            barcode=data["barcode"],
            item_name=data["item_name"],
            quantity=data["quantity"],
            location_code=data["location_code"],
            user=request.user,
            notes=data.get("notes", ""),
        )

        refreshed_loc = _location_queryset().get(pk=location.pk)
        return Response(
            {
                "detail": f"Pallet {pallet.pallet_number} loaded into {location.code}.",
                "pallet": PalletSerializer(pallet).data,
                "location": WarehouseLocationSerializer(refreshed_loc).data,
                "transaction": WarehouseTransactionSerializer(tx).data,
                "summary": get_warehouse_summary(),
            },
            status=status.HTTP_201_CREATED,
        )


class UnloadLocationPalletView(APIView):
    """Unload the active pallet from a storage location (ADMIN and TECHNICIAN only)."""

    permission_classes = [IsAdminOrTechnician]

    def post(self, request, code: str):
        payload = {} if request.data in (None, "") else request.data
        serializer = UnloadPalletInputSerializer(data=payload)
        serializer.is_valid(raise_exception=True)

        pallet, location, tx = unload_pallet_at_location(
            location_code=code,
            user=request.user,
            notes=serializer.validated_data.get("notes", ""),
        )

        refreshed_loc = _location_queryset().get(pk=location.pk)
        return Response(
            {
                "detail": f"Pallet {pallet.pallet_number} unloaded from {location.code}.",
                "pallet": PalletSerializer(pallet).data,
                "location": WarehouseLocationSerializer(refreshed_loc).data,
                "transaction": WarehouseTransactionSerializer(tx).data,
                "summary": get_warehouse_summary(),
            },
            status=status.HTTP_200_OK,
        )


class UnloadPalletByIdView(APIView):
    """Unload an active pallet by its primary key ID (ADMIN and TECHNICIAN only)."""

    permission_classes = [IsAdminOrTechnician]

    def post(self, request, pk: int):
        pallet = Pallet.objects.select_related("location").filter(pk=pk, is_active=True).first()
        if pallet is None or pallet.location is None:
            raise NotFound(detail="Active pallet not found.")

        payload = {} if request.data in (None, "") else request.data
        serializer = UnloadPalletInputSerializer(data=payload)
        serializer.is_valid(raise_exception=True)

        unloaded_pallet, location, tx = unload_pallet_at_location(
            location_code=pallet.location.code,
            user=request.user,
            notes=serializer.validated_data.get("notes", ""),
        )
        refreshed_loc = _location_queryset().get(pk=location.pk)
        return Response(
            {
                "detail": f"Pallet {unloaded_pallet.pallet_number} unloaded from {location.code}.",
                "pallet": PalletSerializer(unloaded_pallet).data,
                "location": WarehouseLocationSerializer(refreshed_loc).data,
                "transaction": WarehouseTransactionSerializer(tx).data,
                "summary": get_warehouse_summary(),
            },
            status=status.HTTP_200_OK,
        )


class TransactionListView(APIView):
    """List warehouse load/unload operation history."""

    permission_classes = [IsAuthenticatedActiveUser]

    def get(self, request):
        try:
            limit = min(max(int(request.query_params.get("limit", 25)), 1), 200)
        except ValueError:
            limit = 25

        action_filter = request.query_params.get("action", "").strip().upper()
        qs = WarehouseTransaction.objects.all()
        if action_filter in ("LOAD", "UNLOAD"):
            qs = qs.filter(action=action_filter)
        qs = qs[:limit]
        return Response(WarehouseTransactionSerializer(qs, many=True).data, status=status.HTTP_200_OK)


def _get_recent_history(days: int = 7):
    sync_today_occupancy_snapshot()
    end_date = timezone.localdate()
    start_date = end_date - timedelta(days=days - 1)
    return OccupancyHistory.objects.filter(
        date__gte=start_date,
        date__lte=end_date,
    ).order_by("date")


class DashboardStatsView(APIView):
    """Aggregate live occupancy metrics, pallet summary, recent activity, and 7-day history."""

    permission_classes = [IsAuthenticatedActiveUser]

    def get(self, request):
        summary = get_warehouse_summary()
        active_pallets = Pallet.objects.filter(is_active=True).select_related("location").order_by("location__code")
        total_units = active_pallets.aggregate(total=Sum("quantity"))["total"] or 0
        recent_transactions = WarehouseTransaction.objects.all()[:12]
        history = _get_recent_history(days=7)

        return Response(
            {
                "total_storage_locations": TOTAL_STORAGE_LOCATIONS,
                "total_occupied_locations": summary["occupied_count"],
                "total_free_locations": summary["free_count"],
                "occupancy_percentage": summary["occupancy_percentage"],
                "total_pallets_in_warehouse": active_pallets.count(),
                "total_units_in_warehouse": total_units,
                "recent_activities": WarehouseTransactionSerializer(recent_transactions, many=True).data,
                "pallet_summary": PalletSerializer(active_pallets, many=True).data,
                "history": OccupancyHistorySerializer(history, many=True).data,
                "history_methodology": HISTORY_CALCULATION_METHOD,
            },
            status=status.HTTP_200_OK,
        )


class OccupancyHistoryView(APIView):
    """Return daily occupancy and free-capacity trend data for the last N days (default 7)."""

    permission_classes = [IsAuthenticatedActiveUser]

    def get(self, request):
        try:
            days = min(max(int(request.query_params.get("days", 7)), 1), 30)
        except ValueError:
            days = 7

        history = _get_recent_history(days=days)
        return Response(
            {
                "days": days,
                "total_storage_locations": TOTAL_STORAGE_LOCATIONS,
                "calculation_method": HISTORY_CALCULATION_METHOD,
                "results": OccupancyHistorySerializer(history, many=True).data,
            },
            status=status.HTTP_200_OK,
        )
