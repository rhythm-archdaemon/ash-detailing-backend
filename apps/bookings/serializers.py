from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from .models import Booking
from apps.catalogue.models import AddOn, ServicePrice, ServiceType, VehicleType
from apps.catalogue.pricing import Discounts, apply_discount, quote

MIN_ADVANCE_DAYS = 1  # earliest bookable date = today + this many days


class AddOnSerializer(serializers.ModelSerializer):
    final_price = serializers.SerializerMethodField()
    discount_percent = serializers.SerializerMethodField()

    class Meta:
        model = AddOn
        fields = ("id", "name", "price", "final_price", "discount_percent")

    def get_discount_percent(self, obj):
        return str(self.context["discounts"].for_addon(obj.pk))

    def get_final_price(self, obj):
        return str(apply_discount(obj.price, self.context["discounts"].for_addon(obj.pk)))


class ServicePriceSerializer(serializers.ModelSerializer):
    final_price = serializers.SerializerMethodField()

    class Meta:
        model = ServicePrice
        fields = ("vehicle_type", "price", "final_price")

    def get_final_price(self, obj):
        return str(apply_discount(obj.price, self.context["discounts"].for_service(obj.service_type_id)))


class ServiceTypeSerializer(serializers.ModelSerializer):
    inclusions = serializers.SlugRelatedField(many=True, read_only=True, slug_field="text")
    prices = ServicePriceSerializer(many=True, read_only=True)
    discount_percent = serializers.SerializerMethodField()

    class Meta:
        model = ServiceType
        fields = (
            "id", "name", "summary", "slots_required", "price_on_request",
            "discount_percent", "inclusions", "prices",
        )

    def get_discount_percent(self, obj):
        return str(self.context["discounts"].for_service(obj.pk))


class BookingCreateSerializer(serializers.ModelSerializer):
    service_type = serializers.PrimaryKeyRelatedField(queryset=ServiceType.objects.filter(is_active=True))
    vehicle_type = serializers.PrimaryKeyRelatedField(queryset=VehicleType.objects.filter(is_active=True))
    addons = serializers.PrimaryKeyRelatedField(
        queryset=AddOn.objects.filter(is_active=True), many=True, required=False
    )

    class Meta:
        model = Booking
        fields = (
            "reference", "status", "total_price",
            "date", "customer_name", "customer_email", "customer_phone", "address",
            "service_type", "vehicle_type", "addons", "notes",
        )
        read_only_fields = ("reference", "status", "total_price")

    def validate_date(self, value):
        earliest = timezone.localdate() + timedelta(days=MIN_ADVANCE_DAYS)
        if value < earliest:
            raise serializers.ValidationError(f"Bookings must be made at least {MIN_ADVANCE_DAYS} day(s) ahead.")
        if Booking.objects.filter(date=value, status=Booking.Status.CONFIRMED).exists():
            raise serializers.ValidationError("This date is no longer available.")
        return value

    def validate(self, attrs):
        service, vehicle = attrs["service_type"], attrs["vehicle_type"]
        if service.price_on_request:
            attrs["service_price"] = None
        else:
            price = ServicePrice.objects.filter(service_type=service, vehicle_type=vehicle).first()
            if price is None:
                raise serializers.ValidationError(
                    {"vehicle_type": "This service is not available for the selected vehicle type."}
                )
            attrs["service_price"] = price.price
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        addons = list(set(validated_data.pop("addons", [])))  # de-duplicate
        addons_price = sum((a.price for a in addons), Decimal("0"))
        service_price = validated_data["service_price"]
        total = None if service_price is None else service_price + addons_price

        booking = Booking.objects.create(**validated_data, addons_price=addons_price, total_price=total)
        booking.addons.set(addons)
        return booking


class CatalogueServicePriceSerializer(serializers.ModelSerializer):
    vehicle_type = serializers.CharField(source="vehicle_type.name")

    class Meta:
        model = ServicePrice
        fields = ("vehicle_type", "price")


class CatalogueServiceSerializer(serializers.ModelSerializer):
    inclusions = serializers.SlugRelatedField(many=True, read_only=True, slug_field="text")
    prices = CatalogueServicePriceSerializer(many=True, read_only=True)

    class Meta:
        model = ServiceType
        fields = (
            "id", "name", "summary", "image", "image_alt", "slots_required",
            "price_on_request", "inclusions", "prices",
        )