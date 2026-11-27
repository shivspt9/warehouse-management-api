from rest_framework import viewsets

from apps.accounts.permissions import IsAdminOrReadOnly
from apps.shuttle.models import Shuttle
from apps.shuttle.serializers import ShuttleSerializer


class ShuttleViewSet(viewsets.ModelViewSet):
    """View shuttle telemetry (all roles) or update shuttle state (Admin only)."""

    queryset = Shuttle.objects.all().order_by("shuttle_id")
    serializer_class = ShuttleSerializer
    permission_classes = [IsAdminOrReadOnly]
    http_method_names = ["get", "patch", "head", "options"]
