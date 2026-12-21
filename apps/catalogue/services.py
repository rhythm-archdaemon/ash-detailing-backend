"""Rules for saving catalogue items, shared by the API serializers."""
from django.db import transaction

from .models import (
    Discount, Package, PlanPerk, PlanPrice, ServiceInclusion, ServicePrice, ServiceType,
)

KEEP = object()  # "leave this alone", as opposed to None, which means "remove it"


class CatalogueError(ValueError):
    """A catalogue rule was broken; the API turns it into a field error."""


def check_service_rules(*, is_active, price_on_request, prices):
    """prices is {vehicle_type_id: price or None}."""
    if is_active and not price_on_request and not any(p is not None for p in prices.values()):
        raise CatalogueError(
            "An active service needs a price for at least one vehicle type, or set price_on_request."
        )


def check_package_rules(*, services):
    if not services:
        raise CatalogueError("A package needs at least one service.")
    if any(s.price_on_request for s in services):
        raise CatalogueError("Services that are quoted on request can't be part of a package.")


def _discount_lookup(target):
    blank = {"service_type": None, "addon": None, "package": None}
    if target is None:
        return {**blank, "scope": Discount.Scope.ALL_SERVICES}
    if isinstance(target, ServiceType):
        return {**blank, "scope": Discount.Scope.SERVICE, "service_type": target}
    if isinstance(target, Package):
        return {**blank, "scope": Discount.Scope.PACKAGE, "package": target}
    return {**blank, "scope": Discount.Scope.ADDON, "addon": target}


def set_discount(target, percent, is_active=True):
    """target is a ServiceType, AddOn, Package, or None for 'all services'. A percent of None removes it."""
    lookup = _discount_lookup(target)
    if percent is None:
        Discount.objects.filter(**lookup).delete()
        return None
    discount, _ = Discount.objects.update_or_create(
        **lookup, defaults={"percent": percent, "is_active": is_active}
    )
    return discount


@transaction.atomic
def save_service(service, *, inclusions=None, prices=None, discount=KEEP):
    """Save an already-validated service together with its related rows.

    inclusions: list of strings, order kept (None leaves them alone).
    prices: {vehicle_type_id: price, or None to stop offering it}; vehicle types not listed are untouched.
    discount: (percent or None, is_active), or KEEP to leave it alone.
    """
    service.save()
    if inclusions is not None:
        service.inclusions.all().delete()
        ServiceInclusion.objects.bulk_create(
            ServiceInclusion(service_type=service, text=text, display_order=i)
            for i, text in enumerate(inclusions)
        )
    for vehicle_id, value in (prices or {}).items():
        if value is None:
            ServicePrice.objects.filter(service_type=service, vehicle_type_id=vehicle_id).delete()
        else:
            ServicePrice.objects.update_or_create(
                service_type=service, vehicle_type_id=vehicle_id, defaults={"price": value}
            )
    if discount is not KEEP:
        set_discount(service, *discount)
    return service


@transaction.atomic
def save_package(package, *, services=None, addons=None, discount=KEEP):
    package.save()
    if services is not None:
        package.services.set(services)
    if addons is not None:
        package.addons.set(addons)
    if discount is not KEEP:
        set_discount(package, *discount)
    return package


@transaction.atomic
def save_plan(plan, *, perks=None, prices=None):
    """perks: list of strings (None leaves them alone).
    prices: {(service_id, vehicle_id): price, or None to remove the member price}; others untouched."""
    plan.save()
    if perks is not None:
        plan.perks.all().delete()
        PlanPerk.objects.bulk_create(
            PlanPerk(plan=plan, text=text, display_order=i) for i, text in enumerate(perks)
        )
    for (service_id, vehicle_id), value in (prices or {}).items():
        lookup = {"plan": plan, "service_type_id": service_id, "vehicle_type_id": vehicle_id}
        if value is None:
            PlanPrice.objects.filter(**lookup).delete()
        else:
            PlanPrice.objects.update_or_create(**lookup, defaults={"price": value})
    return plan