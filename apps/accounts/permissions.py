from rest_framework.permissions import BasePermission, SAFE_METHODS

from apps.accounts.models import UserRole


class IsAuthenticatedActiveUser(BasePermission):
    """Allow access only to authenticated, active users."""

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and user.is_active)


class IsAdminRole(BasePermission):
    """Allow access only to active users with the ADMIN role."""

    message = "Administrator privileges are required for this action."

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role == UserRole.ADMIN
        )


class IsAdminOrTechnician(BasePermission):
    """Allow warehouse stock mutations for ADMIN and TECHNICIAN roles only."""

    message = "Only Administrators and Technicians can perform pallet operations."

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role in (UserRole.ADMIN, UserRole.TECHNICIAN)
        )


class IsAdminOrReadOnly(BasePermission):
    """Allow read access to all active authenticated users, writes only to ADMIN."""

    message = "Administrator privileges are required to modify this resource."

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not (user and user.is_authenticated and user.is_active):
            return False
        if request.method in SAFE_METHODS:
            return True
        return user.role == UserRole.ADMIN
