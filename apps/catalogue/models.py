from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

price_field = {
    "max_digits": 10,
    "decimal_places": 2,
    "validators": [MinValueValidator(Decimal("0.00"))],
}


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

    service_type = models.ForeignKey(
        ServiceType, on_delete=models.CASCADE, related_name="inclusions"
    )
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
        ordering = ["vehicle_type__display_order", "vehicle_type__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["service_type", "vehicle_type"], name="uniq_price_per_service_vehicle"
            )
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


class Discount(models.Model):
    """A percentage off one service, one add-on, or every service. One row per target."""

    class Scope(models.TextChoices):
        ALL_SERVICES = "ALL_SERVICES", "All services"
        SERVICE = "SERVICE", "One service"
        ADDON = "ADDON", "One add-on"

    scope = models.CharField(max_length=12, choices=Scope.choices)
    service_type = models.ForeignKey(
        ServiceType, null=True, blank=True, on_delete=models.CASCADE, related_name="discounts"
    )
    addon = models.ForeignKey(
        AddOn, null=True, blank=True, on_delete=models.CASCADE, related_name="discounts"
    )
    percent = models.DecimalField(
        max_digits=5, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01")), MaxValueValidator(Decimal("100"))],
    )
    is_active = models.BooleanField(default=True, help_text="Untick to switch the discount off.")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                name="discount_target_matches_scope",
                condition=(
                    Q(scope="ALL_SERVICES", service_type__isnull=True, addon__isnull=True)
                    | Q(scope="SERVICE", service_type__isnull=False, addon__isnull=True)
                    | Q(scope="ADDON", service_type__isnull=True, addon__isnull=False)
                ),
            ),
            # NULLs never collide in a unique constraint, so these only limit rows that
            # actually point at a service or add-on.
            models.UniqueConstraint(fields=["service_type"], name="one_discount_per_service"),
            models.UniqueConstraint(fields=["addon"], name="one_discount_per_addon"),
            models.UniqueConstraint(
                fields=["scope"], condition=Q(scope="ALL_SERVICES"), name="one_all_services_discount"
            ),
        ]

    def __str__(self):
        target = self.service_type or self.addon or "all services"
        return f"{self.percent}% off {target}" + ("" if self.is_active else " (off)")
