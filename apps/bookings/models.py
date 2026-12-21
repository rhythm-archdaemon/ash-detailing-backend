from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models, transaction
from django.db.models import Q
from django.utils.crypto import get_random_string

from apps.catalogue.models import AddOn, MembershipPlan, Package, ServiceType, VehicleType

from .slots import (
    BOOKING_SLOT_CHOICES, FULL_DAY, SLOT_CHOICES, SlotError, occupied_slots, resolve_slot,
)

phone_validator = RegexValidator(r"^\+?[0-9][0-9\s\-]{6,19}$", "Enter a valid phone number.")

SLOT_SYNC_FIELDS = {"status", "date", "slot"}


class Booking(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        REJECTED = "REJECTED", "Rejected"  # staff declined a pending request
        CANCELLED = "CANCELLED", "Cancelled"  # a confirmed booking later cancelled

    reference = models.CharField(max_length=8, unique=True, editable=False)
    date = models.DateField()
    slot = models.CharField(max_length=10, choices=BOOKING_SLOT_CHOICES, default=FULL_DAY)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)

    # Customer details. Guests have no account, so these are stored on the booking.
    customer_name = models.CharField(max_length=120)
    customer_email = models.EmailField(blank=True)  # the public form requires it; staff may skip it
    customer_phone = models.CharField(max_length=20, validators=[phone_validator])
    address = models.TextField()
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="bookings"
    )
    plan = models.ForeignKey(
        MembershipPlan, null=True, blank=True, on_delete=models.SET_NULL, related_name="bookings",
        help_text="The plan whose member prices were applied, if any.",
    )

    # What was booked: exactly one of a service or a package
    service_type = models.ForeignKey(
        ServiceType, null=True, blank=True, on_delete=models.PROTECT, related_name="bookings"
    )
    package = models.ForeignKey(
        Package, null=True, blank=True, on_delete=models.PROTECT, related_name="bookings"
    )
    vehicle_type = models.ForeignKey(VehicleType, on_delete=models.PROTECT, related_name="bookings")
    addons = models.ManyToManyField(AddOn, blank=True, related_name="bookings")
    notes = models.TextField("customer notes", blank=True, help_text="Parking details, anything we should know.")
    admin_notes = models.TextField(blank=True, help_text="Internal only. Never exposed publicly.")

    # Price snapshot, so later catalogue changes don't rewrite history (null = quoted later)
    service_price = models.DecimalField(null=True, blank=True, max_digits=10, decimal_places=2)
    addons_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_price = models.DecimalField(null=True, blank=True, max_digits=10, decimal_places=2)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["date", "status"])]
        constraints = [
            models.CheckConstraint(
                name="booking_has_exactly_one_item",
                condition=(
                    Q(service_type__isnull=False, package__isnull=True)
                    | Q(service_type__isnull=True, package__isnull=False)
                ),
            )
        ]

    def __str__(self):
        return f"{self.reference} · {self.customer_name} · {self.date}"

    @property
    def item(self):
        """The service or package that was booked."""
        return self.package if self.package_id else self.service_type

    @property
    def item_name(self):
        return str(self.item) if self.item else ""

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = self._generate_reference()
        update_fields = kwargs.get("update_fields")
        with transaction.atomic():
            super().save(*args, **kwargs)
            if update_fields is None or SLOT_SYNC_FIELDS & set(update_fields):
                self._sync_slots()

    def clean(self):
        """Used by the Django admin. The APIs go through services.py instead."""
        item = self.item
        if item is None or not self.date:
            return
        try:
            self.slot = resolve_slot(item, self.slot)
        except SlotError as exc:
            raise ValidationError({"slot": str(exc)}) from exc
        if self.status == self.Status.CONFIRMED and BookedSlot.conflicts(
            self.date, self.slot, exclude_booking_id=self.pk
        ):
            raise ValidationError({"slot": "That time is already taken by another confirmed booking."})

    def _sync_slots(self):
        """Confirmed bookings hold their slots; everything else holds none."""
        self.slots.all().delete()
        if self.status == self.Status.CONFIRMED:
            BookedSlot.objects.bulk_create(
                BookedSlot(booking=self, date=self.date, slot=s) for s in occupied_slots(self.slot)
            )

    @classmethod
    def _generate_reference(cls):
        while True:
            ref = get_random_string(8, allowed_chars="ABCDEFGHJKLMNPQRSTUVWXYZ23456789")
            if not cls.objects.filter(reference=ref).exists():
                return ref


class BookedSlot(models.Model):
    """One row = one slot on one date held by a CONFIRMED booking.

    The unique constraint is what really prevents double-booking, even under concurrency."""

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="slots")
    date = models.DateField()
    slot = models.CharField(max_length=10, choices=SLOT_CHOICES)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["date", "slot"], name="uniq_slot_per_date")]

    def __str__(self):
        return f"{self.date} {self.slot}"

    @classmethod
    def conflicts(cls, date, slot, exclude_booking_id=None):
        """True if a confirmed booking already holds any slot that `slot` would need."""
        taken = cls.objects.filter(date=date, slot__in=occupied_slots(slot))
        if exclude_booking_id is not None:
            taken = taken.exclude(booking_id=exclude_booking_id)
        return taken.exists()