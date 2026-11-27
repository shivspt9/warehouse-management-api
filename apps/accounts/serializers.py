import re

from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from apps.accounts.models import User, UserRole


USERNAME_REGEX = re.compile(r"^[A-Za-z0-9_.-]{3,50}$")


class UserSerializer(serializers.ModelSerializer):
    """Public user representation — never includes password or hash."""

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "full_name",
            "role",
            "is_active",
            "created_at",
            "updated_at",
            "last_login",
        ]
        read_only_fields = fields


class UserCreateSerializer(serializers.ModelSerializer):
    """Serializer for Admin-created user accounts."""

    password = serializers.CharField(write_only=True, required=True, style={"input_type": "password"})
    role = serializers.ChoiceField(choices=UserRole.choices, default=UserRole.TECHNICIAN)
    email = serializers.EmailField(required=False, allow_blank=True)
    full_name = serializers.CharField(required=False, allow_blank=True, max_length=150)

    class Meta:
        model = User
        fields = ["id", "username", "email", "full_name", "role", "password", "is_active"]
        read_only_fields = ["id"]

    def validate_username(self, value: str) -> str:
        cleaned = value.strip()
        if not USERNAME_REGEX.match(cleaned):
            raise serializers.ValidationError(
                "Username must be 3-50 characters and contain only letters, digits, '.', '_' or '-'."
            )
        if User.objects.filter(username__iexact=cleaned).exists():
            raise serializers.ValidationError("A user with this username already exists.")
        return cleaned

    def validate_email(self, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned and User.objects.filter(email__iexact=cleaned).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return cleaned

    def validate_full_name(self, value: str) -> str:
        return value.strip()

    def validate_password(self, value: str) -> str:
        validate_password(value)
        return value

    def create(self, validated_data):
        password = validated_data.pop("password")
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user

    def to_representation(self, instance):
        return UserSerializer(instance, context=self.context).data


class UserUpdateSerializer(serializers.ModelSerializer):
    """Serializer for Admin updating user role, profile fields, or active status."""

    email = serializers.EmailField(required=False, allow_blank=True)
    full_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    role = serializers.ChoiceField(choices=UserRole.choices, required=False)

    class Meta:
        model = User
        fields = ["email", "full_name", "role", "is_active"]

    def validate_email(self, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned and User.objects.filter(email__iexact=cleaned).exclude(pk=self.instance.pk).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return cleaned

    def validate_full_name(self, value: str) -> str:
        return value.strip()

    def to_representation(self, instance):
        return UserSerializer(instance, context=self.context).data


class PasswordResetSerializer(serializers.Serializer):
    """Serializer for Admin password reset requests."""

    new_password = serializers.CharField(write_only=True, required=True, style={"input_type": "password"})
    confirm_password = serializers.CharField(write_only=True, required=False, style={"input_type": "password"})

    def validate_new_password(self, value: str) -> str:
        user = self.context.get("target_user")
        validate_password(value, user=user)
        return value

    def validate(self, attrs):
        confirm = attrs.get("confirm_password")
        if confirm is not None and attrs["new_password"] != confirm:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        return attrs


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """JWT login serializer returning access/refresh tokens plus sanitized user info."""

    def validate(self, attrs):
        username = attrs.get(self.username_field, "").strip()
        password = attrs.get("password", "")

        existing_user = User.objects.filter(username=username).first()
        if existing_user and not existing_user.is_active and existing_user.check_password(password):
            raise AuthenticationFailed(
                "This user account has been deactivated. Contact an administrator.",
                code="user_inactive",
            )

        user = authenticate(
            request=self.context.get("request"),
            username=username,
            password=password,
        )
        if user is None:
            raise AuthenticationFailed(
                "Invalid username or password.",
                code="no_active_account",
            )
        if not user.is_active:
            raise AuthenticationFailed(
                "This user account has been deactivated. Contact an administrator.",
                code="user_inactive",
            )

        refresh = self.get_token(user)
        return {
            "refresh": str(refresh),
            "access": str(refresh.access_token),
            "user": UserSerializer(user).data,
        }
