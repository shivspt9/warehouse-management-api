from django.urls import path

from apps.warehouse.views import (
    DashboardStatsView,
    LoadPalletView,
    OccupancyHistoryView,
    PalletListView,
    TransactionListView,
    UnloadLocationPalletView,
    UnloadPalletByIdView,
    WarehouseLocationDetailView,
    WarehouseLocationListView,
)

urlpatterns = [
    path("locations/", WarehouseLocationListView.as_view(), name="location-list"),
    path("locations/<str:code>/", WarehouseLocationDetailView.as_view(), name="location-detail"),
    path(
        "locations/<str:code>/unload/",
        UnloadLocationPalletView.as_view(),
        name="location-unload",
    ),
    path("pallets/", PalletListView.as_view(), name="pallet-list"),
    path("pallets/load/", LoadPalletView.as_view(), name="pallet-load"),
    path("pallets/<int:pk>/unload/", UnloadPalletByIdView.as_view(), name="pallet-unload-by-id"),
    path("transactions/", TransactionListView.as_view(), name="transaction-list"),
    path("dashboard/", DashboardStatsView.as_view(), name="dashboard-stats"),
    path("dashboard/history/", OccupancyHistoryView.as_view(), name="dashboard-history"),
]
