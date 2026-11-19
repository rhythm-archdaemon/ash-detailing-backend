from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.utils.crypto import get_random_string

phone_validator = RegexValidator(r"^\+?[0-9][0-9\s\-]{6,19}$", "Enter a valid phone number.")
price_field = {"max_digits": 10, "decimal_places": 2, "validators": [MinValueValidator(0)]}


class VehicleType(models.Model):
    name = models.CharField(max_length=50, unique=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["display_order", "name"]

    def __str__(self):
        return self.name


class ServiceType(models.Model):
    name = models.CharField(max_length=100, unique=True)
    summary = models.CharField(max_length=255, blank=True, help_text="Optional one-line intro.")
    price_on_request = models.BooleanField(
        default=False,
        help_text="Tick for options like 'Not sure', where the price is quoted later.",
    )
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["display_order", "name"]

    def __str__(self):
        return self.name


class ServiceInclusion(models.Model):
    """One bullet point in a service's 'what's included' list."""

    service_type = models.ForeignKey(ServiceType, on_delete=models.CASCADE, related_name="inclusions")
    text = models.CharField(max_length=255)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "id"]

    def __str__(self):
        return self.text


class ServicePrice(models.Model):
    """Price of a service type for one vehicle type."""

    service_type = models.ForeignKey(ServiceType, on_delete=models.CASCADE, related_name="prices")
    vehicle_type = models.ForeignKey(VehicleType, on_delete=models.CASCADE, related_name="+")
    price = models.DecimalField(**price_field)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["service_type", "vehicle_type"], name="uniq_price_per_service_vehicle")
        ]

    def __str__(self):
        return f"{self.service_type} / {self.vehicle_type}: {self.price}"


class AddOn(models.Model):
    name = models.CharField(max_length=100, unique=True)
    price = models.DecimalField(**price_field)
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["display_order", "name"]

    def __str__(self):
        return self.name


class Booking(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        REJECTED = "REJECTED", "Rejected"    # admin declined a pending request
        CANCELLED = "CANCELLED", "Cancelled"  # a confirmed booking later cancelled

    reference = models.CharField(max_length=8, unique=True, editable=False)
    date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)

    # Customer details (no accounts yet, so stored directly on the booking)
    customer_name = models.CharField(max_length=120)
    customer_email = models.EmailField()
    customer_phone = models.CharField(max_length=20, validators=[phone_validator])
    address = models.TextField()

    # Service details
    service_type = models.ForeignKey(ServiceType, on_delete=models.PROTECT, related_name="bookings")
    vehicle_type = models.ForeignKey(VehicleType, on_delete=models.PROTECT, related_name="bookings")
    addons = models.ManyToManyField(AddOn, blank=True, related_name="bookings")
    notes = models.TextField("customer notes", blank=True, help_text="Parking details, anything we should know.")
    admin_notes = models.TextField(blank=True, help_text="Internal only. Never exposed by the API.")

    # Price snapshot at booking time (null when the service is quoted later)
    service_price = models.DecimalField(null=True, blank=True, max_digits=10, decimal_places=2)
    addons_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_price = models.DecimalField(null=True, blank=True, max_digits=10, decimal_places=2)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # Only CONFIRMED bookings block a date, and only one may hold it.
            models.UniqueConstraint(
                fields=["date"],
                condition=Q(status="CONFIRMED"),
                name="uniq_confirmed_booking_per_date",
            )
        ]
        indexes = [models.Index(fields=["date", "status"])]

    def __str__(self):
        return f"{self.reference} · {self.customer_name} · {self.date}"

    def clean(self):
        if self.status == self.Status.CONFIRMED and self.date:
            clash = Booking.objects.filter(date=self.date, status=self.Status.CONFIRMED).exclude(pk=self.pk)
            if clash.exists():
                raise ValidationError({"status": "Another booking is already confirmed for this date."})

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = self._generate_reference()
        super().save(*args, **kwargs)

    @classmethod
    def _generate_reference(cls):
        while True:
            ref = get_random_string(8, allowed_chars="ABCDEFGHJKLMNPQRSTUVWXYZ23456789")
            if not cls.objects.filter(reference=ref).exists():
                return ref