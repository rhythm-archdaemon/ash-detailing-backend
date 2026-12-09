from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models, transaction
from django.utils.crypto import get_random_string

MORNING, AFTERNOON, FULL_DAY = "MORNING", "AFTERNOON", "FULL_DAY"
SINGLE_SLOTS = (MORNING, AFTERNOON)
SLOT_CHOICES = [(MORNING, "Morning"), (AFTERNOON, "Afternoon")]
BOOKING_SLOT_CHOICES = [*SLOT_CHOICES, (FULL_DAY, "Full day")]


def occupied_slots(slot):
    """The single slots taken up by a booking with this slot value."""
    return SINGLE_SLOTS if slot == FULL_DAY else (slot,)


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
    image = models.ImageField(upload_to="services/", blank=True)
    image_alt = models.CharField(
        max_length=255, blank=True,
        help_text="Describe the image for screen readers, e.g. 'A freshly cleaned car interior'.",
    )
    slots_required = models.PositiveSmallIntegerField(
        choices=[(1, "One slot (morning or afternoon)"), (2, "Full day (both slots)")],
        default=1,
    )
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

    @property
    def is_full_day(self):
        return self.slots_required == 2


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


SLOT_SYNC_FIELDS = {"status", "date", "slot"}


class Booking(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        REJECTED = "REJECTED", "Rejected"    # admin declined a pending request
        CANCELLED = "CANCELLED", "Cancelled"  # a confirmed booking later cancelled

    reference = models.CharField(max_length=8, unique=True, editable=False)
    date = models.DateField()
    # Default FULL_DAY applies to rows created before time slots existed: they used to block the whole date.
    slot = models.CharField(max_length=10, choices=BOOKING_SLOT_CHOICES, default=FULL_DAY)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)

    # Customer details (no accounts yet, so stored directly on the booking)
    customer_name = models.CharField(max_length=120)
    customer_email = models.EmailField(blank=True)  # optional for phone bookings; the public form still requires it
    customer_phone = models.CharField(max_length=20, validators=[phone_validator])
    address = models.TextField()

    # Service details
    service_type = models.ForeignKey(ServiceType, on_delete=models.PROTECT, related_name="bookings")
    vehicle_type = models.ForeignKey(VehicleType, on_delete=models.PROTECT, related_name="bookings")
    addons = models.ManyToManyField(AddOn, blank=True, related_name="bookings")
    notes = models.TextField("customer notes", blank=True, help_text="Parking details, anything we should know.")
    admin_notes = models.TextField(blank=True, help_text="Internal only. Never exposed by the API.")

    # Price snapshot (null when the service is quoted later)
    service_price = models.DecimalField(null=True, blank=True, max_digits=10, decimal_places=2)
    addons_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_price = models.DecimalField(null=True, blank=True, max_digits=10, decimal_places=2)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["date", "status"])]

    def __str__(self):
        return f"{self.reference} · {self.customer_name} · {self.date}"

    def clean(self):
        if not (self.service_type_id and self.date and self.slot):
            return
        if self.service_type.is_full_day != (self.slot == FULL_DAY):
            raise ValidationError(
                {"slot": "Full-day services must use 'Full day'; other services need morning or afternoon."}
            )
        if self.status == self.Status.CONFIRMED:
            taken = BookedSlot.objects.filter(date=self.date, slot__in=occupied_slots(self.slot))
            if self.pk:
                taken = taken.exclude(booking_id=self.pk)
            if taken.exists():
                raise ValidationError({"slot": "That time is already taken by another confirmed booking."})

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = self._generate_reference()
        update_fields = kwargs.get("update_fields")
        with transaction.atomic():
            super().save(*args, **kwargs)
            if update_fields is None or SLOT_SYNC_FIELDS & set(update_fields):
                self._sync_slots()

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
    """One row = one slot on one date held by a CONFIRMED booking. The unique constraint prevents double-booking."""

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="slots")
    date = models.DateField()
    slot = models.CharField(max_length=10, choices=SLOT_CHOICES)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["date", "slot"], name="uniq_slot_per_date")]

    def __str__(self):
        return f"{self.date} {self.slot}"