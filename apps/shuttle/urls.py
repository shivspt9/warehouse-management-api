from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.shuttle.views import ShuttleViewSet

router = DefaultRouter()
router.register("shuttles", ShuttleViewSet, basename="shuttle")

urlpatterns = [
    path("", include(router.urls)),
]
