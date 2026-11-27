from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class ShuttleStatus(models.TextChoices):
    IDLE = "IDLE", "Idle"
    ACTIVE = "ACTIVE", "Active"
    CHARGING = "CHARGING", "Charging"
    MAINTENANCE = "MAINTENANCE", "Maintenance"


class Shuttle(models.Model):
    """Automated warehouse aisle shuttle telemetry stored in database."""

    shuttle_id = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=100)
    status = models.CharField(
        max_length=20,
        choices=ShuttleStatus.choices,
        default=ShuttleStatus.IDLE,
        db_index=True,
    )
    battery_percentage = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        default=100,
    )
    current_location = models.CharField(max_length=16, default="A1")
    last_updated = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["shuttle_id"]

    def __str__(self) -> str:
        return f"{self.shuttle_id} ({self.status}, {self.battery_percentage}%)"
