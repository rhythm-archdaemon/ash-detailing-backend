import re

from django.db import transaction

from .models import Discount, ServiceInclusion, ServicePrice, ServiceType

KEEP = object()  # "leave this alone", as opposed to None, which means "remove it"
_BULLET = re.compile(r"^[-*\u2022]\s+")


class CatalogueError(ValueError):
    """A catalogue rule was broken; the API and the forms turn it into a field error."""


def parse_inclusions(text):
    """'- Hand wash\n\nVacuum' -> ['Hand wash', 'Vacuum']"""
    lines = [_BULLET.sub("", line.strip()) for line in text.splitlines()]
    return [line for line in lines if line]


def check_service_rules(*, is_active, price_on_request, prices):
    """prices is {vehicle_type_id: price or None}."""
    if is_active and not price_on_request and not any(p is not None for p in prices.values()):
        raise CatalogueError(
            "An active service needs a price for at least one vehicle type, or tick 'Price on request'."
        )


def _discount_lookup(target):
    if target is None:
        return {"scope": Discount.Scope.ALL_SERVICES, "service_type": None, "addon": None}
    if isinstance(target, ServiceType):
        return {"scope": Discount.Scope.SERVICE, "service_type": target, "addon": None}
    return {"scope": Discount.Scope.ADDON, "service_type": None, "addon": target}


def set_discount(target, percent, is_active=True):
    """target is a ServiceType, an AddOn, or None for 'all services'. A percent of None removes it."""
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
    prices: {vehicle_type_id: price, or None to stop offering it} (vehicle types not listed are untouched).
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