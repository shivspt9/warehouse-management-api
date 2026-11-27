GRID_COLUMNS = ("A", "B", "C", "D", "E")
GRID_ROWS = (1, 2, 3, 4, 5)
TRANSFER_POINT_CODE = "A1"
TOTAL_STORAGE_LOCATIONS = 24
VALID_LOCATION_CODES = {
    f"{col}{row}" for row in GRID_ROWS for col in GRID_COLUMNS
}
STORAGE_LOCATION_CODES = VALID_LOCATION_CODES - {TRANSFER_POINT_CODE}

HISTORY_CALCULATION_METHOD = (
    "Daily occupancy percentage is calculated as (active_occupied_storage_locations / 24) * 100. "
    "Past days record end-of-day snapshots; today's point updates in real time on every load or unload."
)
