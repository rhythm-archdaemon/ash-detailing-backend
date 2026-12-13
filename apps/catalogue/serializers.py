from decimal import Decimal

from django.db import transaction
from rest_framework import serializers

from .models import AddOn, ServiceType, VehicleType
from .pricing import Discounts, apply_discount
from .services import KEEP, CatalogueError, check_service_rules, save_service, set_discount

MAX_IMAGE_BYTES = 5 * 1024 * 1024


def _discounts(serializer):
    """One Discounts lookup per request, shared by every nested serializer."""
    ctx = serializer.context
    if "discounts" not in ctx:
        ctx["discounts"] = Discounts()
    return ctx["discounts"]


def read_discount(obj):
    rows = list(obj.discounts.all())  # at most one row per target; uses the prefetch cache
    return {"percent": str(rows[0].percent), "is_active": rows[0].is_active} if rows else None


# -- Public: what customers see (prices are final, after discounts) ----------


class VehicleTypePublicSerializer(serializers.ModelSerializer):
    class Meta:
        model = VehicleType
        fields = ("id", "name")


class AddOnPublicSerializer(serializers.ModelSerializer):
    final_price = serializers.SerializerMethodField()
    discount_percent = serializers.SerializerMethodField()

    class Meta:
        model = AddOn
        fields = ("id", "name", "price", "final_price", "discount_percent")

    def get_discount_percent(self, obj) -> str:
        return str(_discounts(self).for_addon(obj.pk))

    def get_final_price(self, obj) -> str:
        return str(apply_discount(obj.price, _discounts(self).for_addon(obj.pk)))


class ServicePricePublicSerializer(serializers.Serializer):
    vehicle_type = serializers.IntegerField(source="vehicle_type_id")
    price = serializers.DecimalField(max_digits=10, decimal_places=2)
    final_price = serializers.SerializerMethodField()

    def get_final_price(self, obj) -> str:
        return str(apply_discount(obj.price, _discounts(self).for_service(obj.service_type_id)))


class ServicePublicSerializer(serializers.ModelSerializer):
    image = serializers.ImageField(read_only=True)
    inclusions = serializers.SlugRelatedField(many=True, read_only=True, slug_field="text")
    prices = ServicePricePublicSerializer(many=True, read_only=True)
    discount_percent = serializers.SerializerMethodField()

    class Meta:
        model = ServiceType
        fields = (
            "id", "name", "summary", "image", "image_alt", "slots_required", "price_on_request",
            "discount_percent", "inclusions", "prices",
        )

    def get_discount_percent(self, obj) -> str:
        return str(_discounts(self).for_service(obj.pk))


# -- Manage: what staff read and write ----------------------------------------


class DiscountInputSerializer(serializers.Serializer):
    percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal("0.01"), max_value=Decimal("100"),
        allow_null=True,
    )  # null removes the discount
    is_active = serializers.BooleanField(default=True)


class VehicleTypeManageSerializer(serializers.ModelSerializer):
    class Meta:
        model = VehicleType
        fields = ("id", "name", "display_order", "is_active")


class AddOnManageSerializer(serializers.ModelSerializer):
    discount = DiscountInputSerializer(write_only=True, required=False, allow_null=True)

    class Meta:
        model = AddOn
        fields = ("id", "name", "price", "display_order", "is_active", "discount")

    @staticmethod
    def _apply_discount(addon, discount):
        if discount is KEEP:
            return
        percent, active = (None, True) if discount is None else (discount["percent"], discount["is_active"])
        set_discount(addon, percent, active)

    @transaction.atomic
    def create(self, validated_data):
        discount = validated_data.pop("discount", KEEP)
        addon = super().create(validated_data)
        self._apply_discount(addon, discount)
        return addon

    @transaction.atomic
    def update(self, instance, validated_data):
        discount = validated_data.pop("discount", KEEP)
        addon = super().update(instance, validated_data)
        self._apply_discount(addon, discount)
        return addon

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["discount"] = read_discount(instance)
        data["final_price"] = str(
            apply_discount(instance.price, _discounts(self).for_addon(instance.pk))
        )
        return data


class PriceEntrySerializer(serializers.Serializer):
    vehicle_type = serializers.PrimaryKeyRelatedField(queryset=VehicleType.objects.all())
    price = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0"), allow_null=True
    )  # null stops offering the service for that vehicle type


class ServiceReadSerializer(serializers.ModelSerializer):
    image = serializers.ImageField(read_only=True)
    inclusions = serializers.SerializerMethodField()
    prices = serializers.SerializerMethodField()
    discount = serializers.SerializerMethodField()
    effective_discount_percent = serializers.SerializerMethodField()

    class Meta:
        model = ServiceType
        fields = (
            "id", "name", "summary", "image", "image_alt", "slots_required", "price_on_request",
            "display_order", "is_active", "inclusions", "prices", "discount",
            "effective_discount_percent",
        )

    def get_inclusions(self, obj) -> list[str]:
        return [i.text for i in obj.inclusions.all()]

    def get_prices(self, obj) -> list[dict]:
        percent = _discounts(self).for_service(obj.pk)
        return [
            {
                "vehicle_type": p.vehicle_type_id,
                "price": str(p.price),
                "final_price": str(apply_discount(p.price, percent)),
            }
            for p in obj.prices.all()
        ]

    def get_discount(self, obj) -> dict | None:
        return read_discount(obj)

    def get_effective_discount_percent(self, obj) -> str:
        return str(_discounts(self).for_service(obj.pk))


class ServiceWriteSerializer(serializers.ModelSerializer):
    """Create or edit a service with its bullets, per-vehicle prices and discount in one request.

    Fields left out of a PATCH stay as they are. For prices, vehicle types you don't list are
    untouched."""

    inclusions = serializers.ListField(
        child=serializers.CharField(max_length=255, allow_blank=True), required=False
    )  # blank lines are dropped on save
    prices = PriceEntrySerializer(many=True, required=False)
    discount = DiscountInputSerializer(required=False, allow_null=True)

    class Meta:
        model = ServiceType
        fields = (
            "name", "summary", "image_alt", "slots_required", "price_on_request", "display_order",
            "is_active", "inclusions", "prices", "discount",
        )

    def validate_prices(self, entries):
        ids = [e["vehicle_type"].pk for e in entries]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError("Each vehicle type can appear only once.")
        return entries

    def validate(self, attrs):
        current = self.instance
        existing = {p.vehicle_type_id: p.price for p in current.prices.all()} if current else {}
        incoming = {e["vehicle_type"].pk: e["price"] for e in attrs.get("prices", [])}
        try:
            check_service_rules(
                is_active=attrs.get("is_active", current.is_active if current else True),
                price_on_request=attrs.get(
                    "price_on_request", current.price_on_request if current else False
                ),
                prices={**existing, **incoming},
            )
        except CatalogueError as exc:
            raise serializers.ValidationError({"prices": str(exc)}) from exc
        return attrs

    @staticmethod
    def _extras(data):
        extras = {}
        if "inclusions" in data:
            extras["inclusions"] = [t.strip() for t in data.pop("inclusions") if t.strip()]
        if "prices" in data:
            extras["prices"] = {e["vehicle_type"].pk: e["price"] for e in data.pop("prices")}
        if "discount" in data:
            d = data.pop("discount")
            extras["discount"] = (None, True) if d is None else (d["percent"], d["is_active"])
        return extras

    def create(self, validated_data):
        extras = self._extras(validated_data)
        return save_service(ServiceType(**validated_data), **extras)

    def update(self, instance, validated_data):
        extras = self._extras(validated_data)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        return save_service(instance, **extras)


class ServiceImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceType
        fields = ("image",)

    def validate_image(self, image):
        if image.size > MAX_IMAGE_BYTES:
            raise serializers.ValidationError("Images must be 5 MB or smaller.")
        return image
