from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Tool(models.Model):
    name = models.CharField(max_length=120, unique=True)
    summary = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    brand = models.CharField(max_length=80, blank=True)
    rating = models.DecimalField(
        max_digits=2, decimal_places=1, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("5"))],
        help_text="Our own rating out of 5.",
    )
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["display_order", "name"]

    def __str__(self):
        return self.name


class ToolLink(models.Model):
    """Where to buy it: Amazon or any other store."""

    tool = models.ForeignKey(Tool, on_delete=models.CASCADE, related_name="links")
    label = models.CharField(max_length=60, help_text="The store, e.g. Amazon.")
    url = models.URLField(max_length=500)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "id"]

    def __str__(self):
        return f"{self.tool}: {self.label}"


class ToolImage(models.Model):
    """A photo or GIF of the tool."""

    tool = models.ForeignKey(Tool, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="tools/")
    alt_text = models.CharField(max_length=255, blank=True)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "id"]

    def __str__(self):
        return f"{self.tool}: {self.image.name}"

    @property
    def is_gif(self):
        return self.image.name.lower().endswith(".gif")