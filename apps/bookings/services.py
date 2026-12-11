from decimal import Decimal

from .models import Booking, BookedSlot
from apps.catalogue.models import AddOn, ServicePrice, ServiceType, VehicleType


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


class BookingError(Exception):
    def __init__(self, message, code="invalid"):
        super().__init__(message)
        self.code = code


# action -> (status it requires, status it moves to, past tense)
TRANSITIONS = {
    "confirm": (Booking.Status.PENDING, Booking.Status.CONFIRMED, "confirmed"),
    "reject": (Booking.Status.PENDING, Booking.Status.REJECTED, "rejected"),
    "cancel": (Booking.Status.CONFIRMED, Booking.Status.CANCELLED, "cancelled"),
}


def transition_booking(booking_id, action):
    """The one place the confirm/reject/cancel rules live."""
    required, new_status, verb = TRANSITIONS[action]
    try:
        with transaction.atomic():
            booking = Booking.objects.select_for_update().get(pk=booking_id)
            if booking.status != required:
                raise BookingError(f"Only {required.label.lower()} bookings can be {verb}.", code="wrong_status")
            booking.status = new_status
            booking.save(update_fields=["status", "updated_at"])
    except IntegrityError:  # the slot constraint refused an overlapping confirmation
        raise BookingError("That time is already taken by another confirmed booking.", code="slot_taken")
    return booking