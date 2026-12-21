from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.catalogue.models import MembershipPlan


class Membership(models.Model):
    """A member's subscription. One row per user, reused when they rejoin."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Awaiting first payment"
        ACTIVE = "ACTIVE", "Active"
        CANCELLED = "CANCELLED", "Cancelled (benefits run to the end of the paid period)"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="membership")
    plan = models.ForeignKey(MembershipPlan, on_delete=models.PROTECT, related_name="memberships")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    started_at = models.DateField(null=True, blank=True)
    current_period_end = models.DateField(null=True, blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, help_text="Internal only.")

    def __str__(self):
        return f"{self.user} · {self.plan} · {self.status}"

    def in_force(self, today=None):
        """True while the member gets member prices."""
        today = today or timezone.localdate()
        return (
            self.status in (self.Status.ACTIVE, self.Status.CANCELLED)
            and self.current_period_end is not None
            and self.current_period_end >= today
        )