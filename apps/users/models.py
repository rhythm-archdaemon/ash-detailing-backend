from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Everyone who can sign in.

    is_staff=True means a dashboard admin (the admin API and Django admin).
    account_type MEMBER is a customer with an account, and FIELD_STAFF is a worker who signs up
    to cover an area. Guests who book without an account have no User row at all."""

    class AccountType(models.TextChoices):
        MEMBER = "MEMBER", "Member"
        FIELD_STAFF = "FIELD_STAFF", "Staff (field worker)"

    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=20, blank=True)
    account_type = models.CharField(max_length=12, choices=AccountType.choices, default=AccountType.MEMBER)

    def __str__(self):
        return self.email


class FieldStaffProfile(models.Model):
    """Onboarding record for a field worker. Their working features come later."""

    class Status(models.TextChoices):
        APPLIED = "APPLIED", "Applied"
        IN_TRAINING = "IN_TRAINING", "In training"
        ACTIVE = "ACTIVE", "Active"
        INACTIVE = "INACTIVE", "Inactive"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="field_profile")
    location = models.CharField(max_length=120)
    service_area = models.TextField(blank=True, help_text="Where they will work.")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.APPLIED)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.email} ({self.status})"