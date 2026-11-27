from django.contrib import admin

from apps.shuttle.models import Shuttle


@admin.register(Shuttle)
class ShuttleAdmin(admin.ModelAdmin):
    list_display = ("shuttle_id", "name", "status", "battery_percentage", "current_location", "last_updated")
    list_filter = ("status",)
