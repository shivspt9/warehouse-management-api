from rest_framework import serializers

from apps.shuttle.models import Shuttle
from apps.warehouse.constants import VALID_LOCATION_CODES


class ShuttleSerializer(serializers.ModelSerializer):
    """Serializer for automated shuttle status records."""

    class Meta:
        model = Shuttle
        fields = [
            "id",
            "shuttle_id",
            "name",
            "status",
            "battery_percentage",
            "current_location",
            "last_updated",
            "created_at",
        ]
        read_only_fields = ["id", "shuttle_id", "last_updated", "created_at"]

    def validate_current_location(self, value: str) -> str:
        cleaned = value.strip().upper()
        if cleaned not in VALID_LOCATION_CODES:
            raise serializers.ValidationError("Location must be a valid warehouse coordinate (A1-E5).")
        return cleaned
