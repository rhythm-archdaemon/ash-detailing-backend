from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

price_field = {
    "max_digits": 10,
    "decimal_places": 2,
    "validators": [MinValueValidator(Decimal("0.00"))],
}
percent_field = {
    "max_digits": 5,
    "decimal_places": 2,
    "validators": [MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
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
    """A detailing service. Full detailing always takes the whole day; speed detailing half a day."""

    class Kind(models.TextChoices):
        FULL = "FULL", "Full detailing (full day)"
        SPEED = "SPEED", "Speed detailing (half day)"

    name = models.CharField(max_length=100, unique=True)
    summary = models.CharField(max_length=255, blank=True, help_text="Optional one-line intro.")
    image = models.ImageField(upload_to="services/", blank=True)
    image_alt = models.CharField(
        max_length=255, blank=True,
        help_text="Describe the image for screen readers, e.g. 'A freshly cleaned car interior'.",
    )
    kind = models.CharField(max_length=5, choices=Kind.choices, default=Kind.SPEED)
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
        return self.kind == self.Kind.FULL

    @property
    def slots_required(self):
        return 2 if self.is_full_day else 1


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


class Package(models.Model):
    """A bundle of detailing services and add-ons, e.g. exterior + interior + two add-ons."""

    name = models.CharField(max_length=100, unique=True)
    summary = models.CharField(max_length=255, blank=True)
    image = models.ImageField(upload_to="packages/", blank=True)
    image_alt = models.CharField(max_length=255, blank=True)
    services = models.ManyToManyField(ServiceType, related_name="packages")
    addons = models.ManyToManyField(AddOn, blank=True, related_name="packages")
    bundle_discount_percent = models.DecimalField(
        default=0, help_text="Taken off the combined price of everything in the package.", **percent_field
    )
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["display_order", "name"]

    def __str__(self):
        return self.name

    @property
    def slots_required(self):
        """The slots its services need together, capped at a full day."""
        return min(2, sum(s.slots_required for s in self.services.all())) or 1

    @property
    def is_full_day(self):
        return self.slots_required == 2


class Discount(models.Model):
    """A percentage off one service, one add-on, one package, or every service. One row per target."""

    class Scope(models.TextChoices):
        ALL_SERVICES = "ALL_SERVICES", "All services and packages"
        SERVICE = "SERVICE", "One service"
        ADDON = "ADDON", "One add-on"
        PACKAGE = "PACKAGE", "One package"

    scope = models.CharField(max_length=12, choices=Scope.choices)
    service_type = models.ForeignKey(
        ServiceType, null=True, blank=True, on_delete=models.CASCADE, related_name="discounts"
    )
    addon = models.ForeignKey(
        AddOn, null=True, blank=True, on_delete=models.CASCADE, related_name="discounts"
    )
    package = models.ForeignKey(
        Package, null=True, blank=True, on_delete=models.CASCADE, related_name="discounts"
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
                    Q(scope="ALL_SERVICES", service_type__isnull=True, addon__isnull=True, package__isnull=True)
                    | Q(scope="SERVICE", service_type__isnull=False, addon__isnull=True, package__isnull=True)
                    | Q(scope="ADDON", service_type__isnull=True, addon__isnull=False, package__isnull=True)
                    | Q(scope="PACKAGE", service_type__isnull=True, addon__isnull=True, package__isnull=False)
                ),
            ),
            # NULLs never collide in a unique constraint, so these only limit rows that
            # actually point at something.
            models.UniqueConstraint(fields=["service_type"], name="one_discount_per_service"),
            models.UniqueConstraint(fields=["addon"], name="one_discount_per_addon"),
            models.UniqueConstraint(fields=["package"], name="one_discount_per_package"),
            models.UniqueConstraint(
                fields=["scope"], condition=Q(scope="ALL_SERVICES"), name="one_all_services_discount"
            ),
        ]

    def __str__(self):
        target = self.service_type or self.addon or self.package or "all services"
        return f"{self.percent}% off {target}" + ("" if self.is_active else " (off)")


class MembershipPlan(models.Model):
    """A recurring plan. Members pay `price` each period and get member prices on services."""

    class Period(models.TextChoices):
        MONTHLY = "MONTHLY", "Monthly"
        YEARLY = "YEARLY", "Yearly"

    name = models.CharField(max_length=100, unique=True)
    summary = models.CharField(max_length=255, blank=True)
    price = models.DecimalField(**price_field)
    billing_period = models.CharField(max_length=7, choices=Period.choices, default=Period.MONTHLY)
    default_discount_percent = models.DecimalField(
        default=0,
        help_text="Taken off every service and add-on that has no specific member price below.",
        **percent_field,
    )
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["display_order", "price"]

    def __str__(self):
        return self.name


class PlanPerk(models.Model):
    """One bullet point in a plan's list of benefits."""

    plan = models.ForeignKey(MembershipPlan, on_delete=models.CASCADE, related_name="perks")
    text = models.CharField(max_length=255)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "id"]

    def __str__(self):
        return self.text


class PlanPrice(models.Model):
    """The price a plan's members pay for one service on one vehicle type."""

    plan = models.ForeignKey(MembershipPlan, on_delete=models.CASCADE, related_name="prices")
    service_type = models.ForeignKey(ServiceType, on_delete=models.CASCADE, related_name="plan_prices")
    vehicle_type = models.ForeignKey(VehicleType, on_delete=models.CASCADE, related_name="+")
    price = models.DecimalField(**price_field)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["plan", "service_type", "vehicle_type"], name="uniq_plan_price"
            )
        ]

    def __str__(self):
        return f"{self.plan} / {self.service_type} / {self.vehicle_type}: {self.price}"