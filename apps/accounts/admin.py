from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from apps.accounts.models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "full_name", "email", "role", "is_active", "created_at")
    list_filter = ("role", "is_active", "is_staff")
    fieldsets = BaseUserAdmin.fieldsets + (
        ("WMS Role", {"fields": ("role", "full_name")}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ("WMS Role", {"fields": ("role", "full_name", "email")}),
    )
