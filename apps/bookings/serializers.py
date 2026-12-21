from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from apps.catalogue.models import AddOn, Package, ServiceType, VehicleType

from .models import Booking
from .services import BookingError, create_booking
from .slots import SLOT_CHOICES

MIN_ADVANCE_DAYS = 1  # earliest bookable date = today + this many days


class BookingCreateSerializer(serializers.ModelSerializer):
    """The public booking request. Pricing, slot rules and availability live in services.py.

    Send either service_type or package. Signed-in members are priced on their plan."""

    service_type = serializers.PrimaryKeyRelatedField(
        queryset=ServiceType.objects.filter(is_active=True), required=False, allow_null=True
    )
    package = serializers.PrimaryKeyRelatedField(
        queryset=Package.objects.filter(is_active=True), required=False, allow_null=True
    )
    vehicle_type = serializers.PrimaryKeyRelatedField(queryset=VehicleType.objects.filter(is_active=True))
    addons = serializers.PrimaryKeyRelatedField(
        queryset=AddOn.objects.filter(is_active=True), many=True, required=False
    )
    slot = serializers.ChoiceField(
        choices=SLOT_CHOICES, required=False,
        help_text="MORNING or AFTERNOON. Ignored for full-day services and packages.",
    )
    customer_email = serializers.EmailField()
    member_pricing = serializers.SerializerMethodField()

    class Meta:
        model = Booking
        fields = (
            "reference", "status", "total_price", "discount_amount", "member_pricing",
            "date", "slot", "customer_name", "customer_email", "customer_phone", "address",
            "service_type", "package", "vehicle_type", "addons", "notes",
        )
        read_only_fields = ("reference", "status", "total_price", "discount_amount")

    def get_member_pricing(self, obj) -> bool:
        return obj.plan_id is not None

    def validate_date(self, value):
        earliest = timezone.localdate() + timedelta(days=MIN_ADVANCE_DAYS)
        if value < earliest:
            raise serializers.ValidationError(
                f"Bookings must be made at least {MIN_ADVANCE_DAYS} day(s) ahead."
            )
        return value

    def validate(self, attrs):
        if (attrs.get("service_type") is None) == (attrs.get("package") is None):
            raise serializers.ValidationError({"service_type": "Choose a service or a package."})
        return attrs

    def create(self, validated_data):
        addons = validated_data.pop("addons", [])
        user = getattr(self.context.get("request"), "user", None)
        is_member = bool(user and user.is_authenticated and user.account_type == user.AccountType.MEMBER)
        try:
            return create_booking(addons=addons, member=user if is_member else None, **validated_data)
        except BookingError as exc:
            raise serializers.ValidationError({exc.field or "detail": exc.message}) from exc