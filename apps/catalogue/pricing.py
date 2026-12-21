"""The one place prices are worked out. Everything else asks for a Quote."""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from .models import Discount, Package

CENT = Decimal("0.01")
ZERO = Decimal("0")


def apply_discount(price, percent):
    if not percent:
        return price
    return (price * (Decimal(100) - percent) / Decimal(100)).quantize(CENT, rounding=ROUND_HALF_UP)


def money(value):
    return str(value.quantize(CENT))


class Discounts:
    """The active discounts, loaded once (one query) and reused for a whole request."""

    def __init__(self):
        self.all_services = ZERO
        self.services, self.addons, self.packages = {}, {}, {}
        for d in Discount.objects.filter(is_active=True):
            if d.scope == Discount.Scope.ALL_SERVICES:
                self.all_services = d.percent
            elif d.scope == Discount.Scope.SERVICE:
                self.services[d.service_type_id] = d.percent
            elif d.scope == Discount.Scope.PACKAGE:
                self.packages[d.package_id] = d.percent
            else:
                self.addons[d.addon_id] = d.percent

    def for_service(self, service_id):
        """The best discount wins. They never stack."""
        return max(self.all_services, self.services.get(service_id, ZERO))

    def for_package(self, package_id):
        return max(self.all_services, self.packages.get(package_id, ZERO))

    def for_addon(self, addon_id):
        return self.addons.get(addon_id, ZERO)


class PlanTerms:
    """What a membership plan does to prices. Built once per request."""

    def __init__(self, plan):
        self.plan = plan
        self.percent = plan.default_discount_percent
        self.overrides = {(p.service_type_id, p.vehicle_type_id): p.price for p in plan.prices.all()}

    def service_price(self, service_id, vehicle_id, list_price):
        override = self.overrides.get((service_id, vehicle_id))
        return override if override is not None else apply_discount(list_price, self.percent)

    def addon_price(self, list_price):
        return apply_discount(list_price, self.percent)


def terms_for_user(user):
    """PlanTerms for a signed-in member whose membership is in force, otherwise None."""
    if user is None or not user.is_authenticated:
        return None
    membership = getattr(user, "membership", None)  # reverse one-to-one from the memberships app
    if membership is not None and membership.in_force():
        return PlanTerms(membership.plan)
    return None


def list_price_for(service, vehicle_id):
    for p in service.prices.all():
        if p.vehicle_type_id == vehicle_id:
            return p.price
    return None


def service_final_price(service_id, vehicle_id, list_price, discounts, terms=None):
    """List price, then the member price if there is one, then the best active discount."""
    base = terms.service_price(service_id, vehicle_id, list_price) if terms else list_price
    return apply_discount(base, discounts.for_service(service_id))


def addon_final_price(addon, discounts, terms=None):
    base = terms.addon_price(addon.price) if terms else addon.price
    return apply_discount(base, discounts.for_addon(addon.pk))


def package_prices(package, vehicle_id, discounts, terms=None):
    """(list total, final price) for one vehicle type, or None if the package isn't offered for it.

    Final = components at member prices, minus the bundle discount, minus the best active discount."""
    list_total = base_total = ZERO
    for s in package.services.all():
        list_price = list_price_for(s, vehicle_id)
        if list_price is None or s.price_on_request:
            return None
        list_total += list_price
        base_total += terms.service_price(s.pk, vehicle_id, list_price) if terms else list_price
    for a in package.addons.all():
        list_total += a.price
        base_total += terms.addon_price(a.price) if terms else a.price
    after_bundle = apply_discount(base_total, package.bundle_discount_percent)
    return list_total, apply_discount(after_bundle, discounts.for_package(package.pk))


@dataclass(frozen=True)
class Quote:
    service_price: Decimal | None  # the service or package after discounts; None when quoted later
    addons_price: Decimal  # extra add-ons after discounts
    discount_amount: Decimal  # everything saved against list prices
    total: Decimal | None


def quote(item, vehicle, addons, discounts=None, terms=None):
    """Price a booking of a ServiceType or a Package. Raises ValueError if it isn't offered for the vehicle."""
    discounts = discounts if discounts is not None else Discounts()
    addons = list(addons)
    list_addons = sum((a.price for a in addons), ZERO)
    addons_price = sum((addon_final_price(a, discounts, terms) for a in addons), ZERO)
    saved = list_addons - addons_price

    if isinstance(item, Package):
        prices = package_prices(item, vehicle.pk, discounts, terms)
        if prices is None:
            raise ValueError("This package is not offered for the selected vehicle type.")
        list_total, final = prices
        return Quote(final, addons_price, saved + (list_total - final), final + addons_price)

    if item.price_on_request:
        return Quote(None, addons_price, saved, None)
    list_price = list_price_for(item, vehicle.pk)
    if list_price is None:
        raise ValueError("This service is not offered for the selected vehicle type.")
    final = service_final_price(item.pk, vehicle.pk, list_price, discounts, terms)
    return Quote(final, addons_price, saved + (list_price - final), final + addons_price)