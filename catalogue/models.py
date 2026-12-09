from django.db import models

# Create your models here.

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
