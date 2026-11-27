from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.db import models


class UserRole(models.TextChoices):
    ADMIN = "ADMIN", "Admin"
    TECHNICIAN = "TECHNICIAN", "Technician"
    AUDITOR = "AUDITOR", "Auditor"


class UserManager(DjangoUserManager):
    """Custom manager ensuring superusers always receive the ADMIN role."""

    def create_user(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", UserRole.AUDITOR)
        return super().create_user(username, email=email, password=password, **extra_fields)

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", UserRole.ADMIN)
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields.get("role") != UserRole.ADMIN:
            raise ValueError("Superuser must have role='ADMIN'.")
        return super().create_superuser(username, email=email, password=password, **extra_fields)


class User(AbstractUser):
    """Application user with explicit WMS role-based access control."""

    role = models.CharField(
        max_length=20,
        choices=UserRole.choices,
        default=UserRole.AUDITOR,
        db_index=True,
    )
    full_name = models.CharField(max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    class Meta:
        ordering = ["-created_at", "username"]

    @property
    def is_admin(self) -> bool:
        return self.role == UserRole.ADMIN

    @property
    def is_technician(self) -> bool:
        return self.role == UserRole.TECHNICIAN

    @property
    def is_auditor(self) -> bool:
        return self.role == UserRole.AUDITOR

    def __str__(self) -> str:
        return f"{self.username} ({self.role})"
