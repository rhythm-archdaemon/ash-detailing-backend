from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from apps.catalogue.models import AddOn, ServiceType, VehicleType

from .models import Booking
from .services import BookingError, create_booking
from .slots import SLOT_CHOICES

MIN_ADVANCE_DAYS = 1  # earliest bookable date = today + this many days


class BookingCreateSerializer(serializers.ModelSerializer):
    """The public booking request. Pricing, slot rules and availability live in services.py."""

    service_type = serializers.PrimaryKeyRelatedField(queryset=ServiceType.objects.filter(is_active=True))
    vehicle_type = serializers.PrimaryKeyRelatedField(queryset=VehicleType.objects.filter(is_active=True))
    addons = serializers.PrimaryKeyRelatedField(
        queryset=AddOn.objects.filter(is_active=True), many=True, required=False
    )
    slot = serializers.ChoiceField(
        choices=SLOT_CHOICES, required=False,
        help_text="MORNING or AFTERNOON. Ignored for full-day services.",
    )
    customer_email = serializers.EmailField()

    class Meta:
        model = Booking
        fields = (
            "reference", "status", "total_price", "discount_amount",
            "date", "slot", "customer_name", "customer_email", "customer_phone", "address",
            "service_type", "vehicle_type", "addons", "notes",
        )
        read_only_fields = ("reference", "status", "total_price", "discount_amount")

    def validate_date(self, value):
        earliest = timezone.localdate() + timedelta(days=MIN_ADVANCE_DAYS)
        if value < earliest:
            raise serializers.ValidationError(
                f"Bookings must be made at least {MIN_ADVANCE_DAYS} day(s) ahead."
            )
        return value

    def create(self, validated_data):
        addons = validated_data.pop("addons", [])
        try:
            return create_booking(addons=addons, **validated_data)
        except BookingError as exc:
            raise serializers.ValidationError({exc.field or "detail": exc.message}) from exc
