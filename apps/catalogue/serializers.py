from decimal import Decimal

from django.db import transaction
from rest_framework import serializers

from apps.users.api import check_image_size

from .models import AddOn, MembershipPlan, Package, ServiceType, VehicleType
from .pricing import (
    Discounts, PlanTerms, addon_final_price, apply_discount, money, package_prices, service_final_price,
)
from .services import (
    KEEP, CatalogueError, check_package_rules, check_service_rules, save_package, save_plan,
    save_service, set_discount,
)


def _discounts(serializer):
    """One Discounts lookup per request, shared by every nested serializer."""
    ctx = serializer.context
    if "discounts" not in ctx:
        ctx["discounts"] = Discounts()
    return ctx["discounts"]


def _terms(serializer):
    return serializer.context.get("terms")  # PlanTerms for a signed-in member, else None


def read_discount(obj):
    rows = list(obj.discounts.all())  # at most one row per target; uses the prefetch cache
    return {"percent": str(rows[0].percent), "is_active": rows[0].is_active} if rows else None


def package_price_rows(package, vehicles, discounts, terms=None):
    rows = []
    for vehicle in vehicles:
        got = package_prices(package, vehicle.pk, discounts, terms)
        if got:
            rows.append({"vehicle_type": vehicle.pk, "price": money(got[0]), "final_price": money(got[1])})
    return rows


def _clean_lines(lines):
    return [t.strip() for t in lines if t.strip()]


# -- Public: what customers see (prices are final: member price, then discounts) ------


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
        return money(addon_final_price(obj, _discounts(self), _terms(self)))


class ServicePricePublicSerializer(serializers.Serializer):
    vehicle_type = serializers.IntegerField(source="vehicle_type_id")
    price = serializers.DecimalField(max_digits=10, decimal_places=2)
    final_price = serializers.SerializerMethodField()

    def get_final_price(self, obj) -> str:
        return money(
            service_final_price(obj.service_type_id, obj.vehicle_type_id, obj.price, _discounts(self), _terms(self))
        )


class ServicePublicSerializer(serializers.ModelSerializer):
    image = serializers.ImageField(read_only=True)
    slots_required = serializers.IntegerField(read_only=True)
    inclusions = serializers.SlugRelatedField(many=True, read_only=True, slug_field="text")
    prices = ServicePricePublicSerializer(many=True, read_only=True)
    discount_percent = serializers.SerializerMethodField()

    class Meta:
        model = ServiceType
        fields = (
            "id", "name", "summary", "image", "image_alt", "kind", "slots_required", "price_on_request",
            "discount_percent", "inclusions", "prices",
        )

    def get_discount_percent(self, obj) -> str:
        return str(_discounts(self).for_service(obj.pk))


class PackagePublicSerializer(serializers.ModelSerializer):
    image = serializers.ImageField(read_only=True)
    slots_required = serializers.IntegerField(read_only=True)
    services = serializers.SerializerMethodField()
    addons = serializers.SerializerMethodField()
    discount_percent = serializers.SerializerMethodField()
    prices = serializers.SerializerMethodField()

    class Meta:
        model = Package
        fields = (
            "id", "name", "summary", "image", "image_alt", "slots_required", "bundle_discount_percent",
            "discount_percent", "services", "addons", "prices",
        )

    def get_services(self, obj) -> list[dict]:
        return [{"id": s.pk, "name": s.name, "kind": s.kind} for s in obj.services.all()]

    def get_addons(self, obj) -> list[dict]:
        return [{"id": a.pk, "name": a.name} for a in obj.addons.all()]

    def get_discount_percent(self, obj) -> str:
        return str(_discounts(self).for_package(obj.pk))

    def get_prices(self, obj) -> list[dict]:
        return package_price_rows(obj, self.context["vehicles"], _discounts(self), _terms(self))


class PlanPublicSerializer(serializers.ModelSerializer):
    perks = serializers.SerializerMethodField()
    service_deals = serializers.SerializerMethodField(
        help_text="Per service: the cheapest list price and the cheapest member price ('from')."
    )

    class Meta:
        model = MembershipPlan
        fields = (
            "id", "name", "summary", "price", "billing_period", "default_discount_percent",
            "perks", "service_deals",
        )

    def get_perks(self, obj) -> list[str]:
        return [p.text for p in obj.perks.all()]

    def get_service_deals(self, obj) -> list[dict]:
        terms = PlanTerms(obj)
        deals = []
        for service in self.context["services"]:
            rows = [p for p in service.prices.all() if p.vehicle_type_id in self.context["vehicle_ids"]]
            if service.price_on_request or not rows:
                continue
            deals.append({
                "service_type": service.pk,
                "name": service.name,
                "list_from": money(min(p.price for p in rows)),
                "member_from": money(min(terms.service_price(service.pk, p.vehicle_type_id, p.price) for p in rows)),
            })
        return deals


# -- Manage: what admins read and write ---------------------------------------------


class DiscountInputSerializer(serializers.Serializer):
    percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal("0.01"), max_value=Decimal("100"),
        allow_null=True,
    )  # null removes the discount
    is_active = serializers.BooleanField(default=True)


def _discount_tuple(data):
    return (None, True) if data is None else (data["percent"], data["is_active"])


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
        if discount is not KEEP:
            set_discount(addon, *_discount_tuple(discount))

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
        data["final_price"] = money(apply_discount(instance.price, _discounts(self).for_addon(instance.pk)))
        return data


class PriceEntrySerializer(serializers.Serializer):
    vehicle_type = serializers.PrimaryKeyRelatedField(queryset=VehicleType.objects.all())
    price = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0"), allow_null=True
    )  # null stops offering the service for that vehicle type


class ServiceReadSerializer(serializers.ModelSerializer):
    image = serializers.ImageField(read_only=True)
    slots_required = serializers.IntegerField(read_only=True)
    inclusions = serializers.SerializerMethodField()
    prices = serializers.SerializerMethodField()
    discount = serializers.SerializerMethodField()
    effective_discount_percent = serializers.SerializerMethodField()

    class Meta:
        model = ServiceType
        fields = (
            "id", "name", "summary", "image", "image_alt", "kind", "slots_required", "price_on_request",
            "display_order", "is_active", "inclusions", "prices", "discount", "effective_discount_percent",
        )

    def get_inclusions(self, obj) -> list[str]:
        return [i.text for i in obj.inclusions.all()]

    def get_prices(self, obj) -> list[dict]:
        percent = _discounts(self).for_service(obj.pk)
        return [
            {"vehicle_type": p.vehicle_type_id, "price": str(p.price),
             "final_price": money(apply_discount(p.price, percent))}
            for p in obj.prices.all()
        ]

    def get_discount(self, obj) -> dict | None:
        return read_discount(obj)

    def get_effective_discount_percent(self, obj) -> str:
        return str(_discounts(self).for_service(obj.pk))


class ServiceWriteSerializer(serializers.ModelSerializer):
    """Create or edit a service with its bullets, per-vehicle prices and discount in one request.

    Fields left out of a PATCH stay as they are. For prices, vehicle types you don't list are untouched."""

    inclusions = serializers.ListField(
        child=serializers.CharField(max_length=255, allow_blank=True), required=False
    )  # blank lines are dropped on save
    prices = PriceEntrySerializer(many=True, required=False)
    discount = DiscountInputSerializer(required=False, allow_null=True)

    class Meta:
        model = ServiceType
        fields = (
            "name", "summary", "image_alt", "kind", "price_on_request", "display_order",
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
                price_on_request=attrs.get("price_on_request", current.price_on_request if current else False),
                prices={**existing, **incoming},
            )
        except CatalogueError as exc:
            raise serializers.ValidationError({"prices": str(exc)}) from exc
        return attrs

    @staticmethod
    def _extras(data):
        extras = {}
        if "inclusions" in data:
            extras["inclusions"] = _clean_lines(data.pop("inclusions"))
        if "prices" in data:
            extras["prices"] = {e["vehicle_type"].pk: e["price"] for e in data.pop("prices")}
        if "discount" in data:
            extras["discount"] = _discount_tuple(data.pop("discount"))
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
        return check_image_size(image)


class PackageReadSerializer(serializers.ModelSerializer):
    image = serializers.ImageField(read_only=True)
    slots_required = serializers.IntegerField(read_only=True)
    services = serializers.SerializerMethodField()
    addons = serializers.SerializerMethodField()
    discount = serializers.SerializerMethodField()
    prices = serializers.SerializerMethodField()

    class Meta:
        model = Package
        fields = (
            "id", "name", "summary", "image", "image_alt", "bundle_discount_percent", "display_order",
            "is_active", "slots_required", "services", "addons", "discount", "prices",
        )

    def get_services(self, obj) -> list[dict]:
        return [{"id": s.pk, "name": s.name, "kind": s.kind} for s in obj.services.all()]

    def get_addons(self, obj) -> list[dict]:
        return [{"id": a.pk, "name": a.name} for a in obj.addons.all()]

    def get_discount(self, obj) -> dict | None:
        return read_discount(obj)

    def get_prices(self, obj) -> list[dict]:
        return package_price_rows(obj, self.context["vehicles"], _discounts(self))


class PackageWriteSerializer(serializers.ModelSerializer):
    services = serializers.PrimaryKeyRelatedField(queryset=ServiceType.objects.all(), many=True, required=False)
    addons = serializers.PrimaryKeyRelatedField(queryset=AddOn.objects.all(), many=True, required=False)
    discount = DiscountInputSerializer(required=False, allow_null=True)

    class Meta:
        model = Package
        fields = (
            "name", "summary", "image_alt", "bundle_discount_percent", "display_order", "is_active",
            "services", "addons", "discount",
        )

    def validate(self, attrs):
        current = self.instance
        services = attrs.get("services", list(current.services.all()) if current else [])
        try:
            check_package_rules(services=services)
        except CatalogueError as exc:
            raise serializers.ValidationError({"services": str(exc)}) from exc
        return attrs

    @staticmethod
    def _extras(data):
        extras = {key: data.pop(key) for key in ("services", "addons") if key in data}
        if "discount" in data:
            extras["discount"] = _discount_tuple(data.pop("discount"))
        return extras

    def create(self, validated_data):
        extras = self._extras(validated_data)
        return save_package(Package(**validated_data), **extras)

    def update(self, instance, validated_data):
        extras = self._extras(validated_data)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        return save_package(instance, **extras)


class PackageImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Package
        fields = ("image",)

    def validate_image(self, image):
        return check_image_size(image)


class PlanPriceInputSerializer(serializers.Serializer):
    service_type = serializers.PrimaryKeyRelatedField(queryset=ServiceType.objects.all())
    vehicle_type = serializers.PrimaryKeyRelatedField(queryset=VehicleType.objects.all())
    price = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0"), allow_null=True
    )  # null removes the member price (the plan's default discount applies instead)


class PlanReadSerializer(serializers.ModelSerializer):
    perks = serializers.SerializerMethodField()
    prices = serializers.SerializerMethodField()

    class Meta:
        model = MembershipPlan
        fields = (
            "id", "name", "summary", "price", "billing_period", "default_discount_percent",
            "display_order", "is_active", "perks", "prices",
        )

    def get_perks(self, obj) -> list[str]:
        return [p.text for p in obj.perks.all()]

    def get_prices(self, obj) -> list[dict]:
        return [
            {"service_type": p.service_type_id, "vehicle_type": p.vehicle_type_id, "price": str(p.price)}
            for p in obj.prices.all()
        ]


class PlanWriteSerializer(serializers.ModelSerializer):
    perks = serializers.ListField(child=serializers.CharField(max_length=255, allow_blank=True), required=False)
    prices = PlanPriceInputSerializer(many=True, required=False)

    class Meta:
        model = MembershipPlan
        fields = (
            "name", "summary", "price", "billing_period", "default_discount_percent",
            "display_order", "is_active", "perks", "prices",
        )

    def validate_prices(self, entries):
        keys = [(e["service_type"].pk, e["vehicle_type"].pk) for e in entries]
        if len(keys) != len(set(keys)):
            raise serializers.ValidationError("Each service and vehicle type can appear only once.")
        return entries

    @staticmethod
    def _extras(data):
        extras = {}
        if "perks" in data:
            extras["perks"] = _clean_lines(data.pop("perks"))
        if "prices" in data:
            extras["prices"] = {
                (e["service_type"].pk, e["vehicle_type"].pk): e["price"] for e in data.pop("prices")
            }
        return extras

    def create(self, validated_data):
        extras = self._extras(validated_data)
        return save_plan(MembershipPlan(**validated_data), **extras)

    def update(self, instance, validated_data):
        extras = self._extras(validated_data)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        return save_plan(instance, **extras)