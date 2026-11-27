from django.db.models import Q
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.accounts.models import User, UserRole
from apps.accounts.permissions import IsAdminRole, IsAuthenticatedActiveUser
from apps.accounts.serializers import (
    CustomTokenObtainPairSerializer,
    PasswordResetSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
)


class LoginView(TokenObtainPairView):
    """Authenticate user credentials and issue JWT access/refresh tokens."""

    permission_classes = [AllowAny]
    authentication_classes = []
    serializer_class = CustomTokenObtainPairSerializer


class RefreshView(TokenRefreshView):
    """Rotate refresh token and issue a fresh access token."""

    permission_classes = [AllowAny]
    authentication_classes = []


class LogoutView(APIView):
    """Blacklist the provided refresh token to complete server-side logout."""

    permission_classes = [IsAuthenticatedActiveUser]

    def post(self, request):
        refresh_token = request.data.get("refresh") if isinstance(request.data, dict) else None
        if refresh_token is not None:
            if not isinstance(refresh_token, str) or not refresh_token.strip():
                return Response(
                    {"detail": "Invalid refresh token format."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                token = RefreshToken(refresh_token)
                token.blacklist()
            except TokenError:
                return Response(
                    {"detail": "Invalid or expired refresh token."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        return Response({"detail": "Successfully logged out."}, status=status.HTTP_200_OK)


class CurrentUserView(APIView):
    """Return the currently authenticated user's profile."""

    permission_classes = [IsAuthenticatedActiveUser]

    def get(self, request):
        return Response(UserSerializer(request.user).data, status=status.HTTP_200_OK)


class UserViewSet(viewsets.ModelViewSet):
    """Admin-only user management endpoints."""

    queryset = User.objects.all().order_by("-created_at", "username")
    permission_classes = [IsAdminRole]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_serializer_class(self):
        if self.action == "create":
            return UserCreateSerializer
        if self.action in ("partial_update", "update"):
            return UserUpdateSerializer
        if self.action == "reset_password":
            return PasswordResetSerializer
        return UserSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        search = self.request.query_params.get("search", "").strip()
        role = self.request.query_params.get("role", "").strip().upper()
        is_active_param = self.request.query_params.get("is_active", "").strip().lower()

        if search:
            qs = qs.filter(
                Q(username__icontains=search)
                | Q(full_name__icontains=search)
                | Q(email__icontains=search)
            )
        if role in UserRole.values:
            qs = qs.filter(role=role)
        if is_active_param in ("true", "false"):
            qs = qs.filter(is_active=(is_active_param == "true"))
        return qs

    def perform_update(self, serializer):
        target_user = self.get_object()
        new_role = serializer.validated_data.get("role", target_user.role)
        new_active = serializer.validated_data.get("is_active", target_user.is_active)

        if target_user.pk == self.request.user.pk:
            if not new_active:
                raise ValidationError({"is_active": "You cannot deactivate your own admin account."})
            if new_role != UserRole.ADMIN:
                raise ValidationError({"role": "You cannot remove your own ADMIN role."})

        serializer.save()

    def destroy(self, request, *args, **kwargs):
        target_user = self.get_object()
        if target_user.pk == request.user.pk:
            return Response(
                {"detail": "You cannot delete your own active administrator account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target_user.delete()
        return Response({"detail": "User access removed successfully."}, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="reset-password")
    def reset_password(self, request, pk=None):
        target_user = self.get_object()
        serializer = PasswordResetSerializer(
            data=request.data,
            context={"target_user": target_user},
        )
        serializer.is_valid(raise_exception=True)
        target_user.set_password(serializer.validated_data["new_password"])
        target_user.save(update_fields=["password", "updated_at"])
        return Response(
            {
                "detail": f"Password updated for user '{target_user.username}'.",
                "user": UserSerializer(target_user).data,
            },
            status=status.HTTP_200_OK,
        )
