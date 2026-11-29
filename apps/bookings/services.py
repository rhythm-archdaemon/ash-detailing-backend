from decimal import Decimal

from .models import BookedSlot, ServicePrice


def taken_slots(day):
    """Slots held by confirmed bookings on one date."""
    return set(BookedSlot.objects.filter(date=day).values_list("slot", flat=True))


def taken_by_date(start, end):
    """{'2026-12-05': ['MORNING'], ...} for dates in [start, end). Dates with nothing taken are omitted."""
    rows = (
        BookedSlot.objects.filter(date__gte=start, date__lt=end)
        .order_by("date", "slot")
        .values_list("date", "slot")
    )
    result = {}
    for day, slot in rows:
        result.setdefault(day.isoformat(), []).append(slot)
    return result


def quote(service, vehicle, addons):
    """Returns (service_price or None, addons_price, total or None).

    Raises ValueError if the service has no price for this vehicle type."""
    addons_price = sum((a.price for a in addons), Decimal("0"))
    if service.price_on_request:
        return None, addons_price, None
    price = (
        ServicePrice.objects.filter(service_type=service, vehicle_type=vehicle)
        .values_list("price", flat=True)
        .first()
    )
    if price is None:
        raise ValueError("This service is not offered for the selected vehicle type.")
    return price, addons_price, price + addons_price