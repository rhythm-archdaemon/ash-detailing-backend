"""Booking rules. Views, serializers, the admin and the seed command all go through here.

What lives here: slot availability, creating and editing bookings with a price snapshot, and
the confirm / reject / cancel transitions."""
from django.db import IntegrityError, transaction

from apps.catalogue.pricing import quote

from .models import BookedSlot, Booking
from .slots import SlotError, resolve_slot

SLOT_TAKEN = "That time is already taken by another confirmed booking."


class BookingError(Exception):
    """A booking rule was broken. `field` names the input at fault, when there is one."""

    def __init__(self, message, code="invalid", field=None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.field = field


# -- Availability --------------------------------------------------------------


def taken_slots(day):
    """Slots held by confirmed bookings on one date."""
    return set(BookedSlot.objects.filter(date=day).values_list("slot", flat=True))


def taken_by_date(start, end):
    """{'2026-12-05': ['MORNING'], ...} for dates in [start, end). Free dates are omitted."""
    rows = (
        BookedSlot.objects.filter(date__gte=start, date__lt=end)
        .order_by("date", "slot")
        .values_list("date", "slot")
    )
    result = {}
    for day, slot in rows:
        result.setdefault(day.isoformat(), []).append(slot)
    return result


def slot_for(service, requested):
    try:
        return resolve_slot(service, requested)
    except SlotError as exc:
        raise BookingError(str(exc), code="invalid_slot", field="slot") from exc


def ensure_slots_free(day, slot, exclude_booking_id=None):
    if BookedSlot.conflicts(day, slot, exclude_booking_id=exclude_booking_id):
        raise BookingError(SLOT_TAKEN, code="slot_taken", field="slot")


# -- Pricing -------------------------------------------------------------------


def price_booking(service, vehicle, addons):
    try:
        return quote(service, vehicle, addons)
    except ValueError as exc:
        raise BookingError(str(exc), code="not_offered", field="vehicle_type") from exc


def _apply_quote(booking, q):
    booking.service_price = q.service_price
    booking.addons_price = q.addons_price
    booking.discount_amount = q.discount_amount
    booking.total_price = q.total


def _unique(addons):
    return list(dict.fromkeys(addons))  # drop repeats, keep order


# -- Create and edit -----------------------------------------------------------


def create_booking(
    *, service_type, vehicle_type, addons=(), slot=None, status=Booking.Status.PENDING,
    total_price=None, **fields,
):
    """Create a booking with its price snapshot. `fields` holds date, customer details, notes.

    total_price overrides the catalogue total (staff agreeing a price by phone)."""
    if status not in (Booking.Status.PENDING, Booking.Status.CONFIRMED):
        raise BookingError("A new booking starts as pending or confirmed.", field="status")
    addons = _unique(addons)
    slot = slot_for(service_type, slot)
    ensure_slots_free(fields["date"], slot)
    q = price_booking(service_type, vehicle_type, addons)

    booking = Booking(
        service_type=service_type, vehicle_type=vehicle_type, slot=slot, status=status, **fields
    )
    _apply_quote(booking, q)
    if total_price is not None:
        booking.total_price = total_price
    try:
        with transaction.atomic():
            booking.save()
            booking.addons.set(addons)
    except IntegrityError as exc:  # someone confirmed the same slot a moment ago
        raise BookingError(SLOT_TAKEN, code="slot_taken", field="slot") from exc
    return booking


def update_booking(booking, changes, *, addons=None, total_price=None):
    """Edit a booking. `changes` holds only the fields being changed.

    Changing the service, vehicle or add-ons re-prices from today's catalogue.
    total_price, when given, sets the agreed total afterwards."""
    service = changes.get("service_type", booking.service_type)
    vehicle = changes.get("vehicle_type", booking.vehicle_type)
    day = changes.get("date", booking.date)
    slot = slot_for(service, changes.get("slot", booking.slot))

    if booking.status == Booking.Status.CONFIRMED and (day, slot) != (booking.date, booking.slot):
        ensure_slots_free(day, slot, exclude_booking_id=booking.pk)

    new_addons = _unique(addons) if addons is not None else list(booking.addons.all())
    reprice = "service_type" in changes or "vehicle_type" in changes or addons is not None
    q = price_booking(service, vehicle, new_addons) if reprice else None

    for name, value in changes.items():
        setattr(booking, name, value)
    booking.slot = slot
    if q is not None:
        _apply_quote(booking, q)
    if total_price is not None:
        booking.total_price = total_price

    try:
        with transaction.atomic():
            booking.save()
            if addons is not None:
                booking.addons.set(new_addons)
    except IntegrityError as exc:
        raise BookingError(SLOT_TAKEN, code="slot_taken", field="slot") from exc
    return booking


# -- Status transitions --------------------------------------------------------

Status = Booking.Status

# action -> (status it requires, status it moves to, past tense)
TRANSITIONS = {
    "confirm": (Status.PENDING, Status.CONFIRMED, "confirmed"),
    "reject": (Status.PENDING, Status.REJECTED, "rejected"),
    "cancel": (Status.CONFIRMED, Status.CANCELLED, "cancelled"),
}


def transition_booking(booking_id, action):
    """The one place the confirm / reject / cancel rules live."""
    required, new_status, verb = TRANSITIONS[action]
    try:
        with transaction.atomic():
            booking = Booking.objects.select_for_update().get(pk=booking_id)
            if booking.status != required:
                raise BookingError(
                    f"Only {required.label.lower()} bookings can be {verb}.", code="wrong_status"
                )
            if new_status == Status.CONFIRMED:
                ensure_slots_free(booking.date, booking.slot, exclude_booking_id=booking.pk)
            booking.status = new_status
            booking.save(update_fields=["status", "updated_at"])
    except IntegrityError as exc:  # the slot constraint refused an overlapping confirmation
        raise BookingError(SLOT_TAKEN, code="slot_taken") from exc
    return booking
