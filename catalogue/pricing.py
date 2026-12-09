from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from .models import AddOn, Discount, ServicePrice, ServiceType

CENT = Decimal("0.01")
ZERO = Decimal("0")


def apply_discount(price, percent):
    if not percent:
        return price
    return (price * (Decimal(100) - percent) / Decimal(100)).quantize(CENT, rounding=ROUND_HALF_UP)


class Discounts:
    """The active discounts, loaded once (one query) and reused for a whole request."""

    def __init__(self):
        self.all_services = ZERO
        self.services, self.addons = {}, {}
        for d in Discount.objects.filter(is_active=True):
            if d.scope == Discount.Scope.ALL_SERVICES:
                self.all_services = d.percent
            elif d.scope == Discount.Scope.SERVICE:
                self.services[d.service_type_id] = d.percent
            else:
                self.addons[d.addon_id] = d.percent

    def for_service(self, service_id):
        """The best discount wins. They never stack."""
        return max(self.all_services, self.services.get(service_id, ZERO))

    def for_addon(self, addon_id):
        return self.addons.get(addon_id, ZERO)


@dataclass(frozen=True)
class Quote:
    service_price: Decimal | None  # after discount; None when the service is quoted later
    addons_price: Decimal          # after discount
    discount_amount: Decimal       # total saved against list prices
    total: Decimal | None


def quote(service, vehicle, addons, discounts=None):
    """Price a booking. Raises ValueError if the service isn't offered for this vehicle type."""
    discounts = discounts if discounts is not None else Discounts()
    list_addons = sum((a.price for a in addons), ZERO)
    addons_price = sum((apply_discount(a.price, discounts.for_addon(a.pk)) for a in addons), ZERO)
    saved = list_addons - addons_price

    if service.price_on_request:
        return Quote(None, addons_price, saved, None)

    list_price = (
        ServicePrice.objects.filter(service_type=service, vehicle_type=vehicle)
        .values_list("price", flat=True)
        .first()
    )
    if list_price is None:
        raise ValueError("This service is not offered for the selected vehicle type.")
    service_price = apply_discount(list_price, discounts.for_service(service.pk))
    return Quote(service_price, addons_price, saved + (list_price - service_price), service_price + addons_price)


def catalogue_pricing():
    """Final (discounted) prices as plain data for the dashboard booking form's live price panel."""
    discounts = Discounts()
    return {
        "services": {
            str(s.pk): {
                "onRequest": s.price_on_request,
                "fullDay": s.is_full_day,
                "prices": {
                    str(p.vehicle_type_id): str(apply_discount(p.price, discounts.for_service(s.pk)))
                    for p in s.prices.all()
                },
            }
            for s in ServiceType.objects.prefetch_related("prices")
        },
        "addons": {str(a.pk): str(apply_discount(a.price, discounts.for_addon(a.pk))) for a in AddOn.objects.all()},
    }