"""Booking rules. Views, serializers, the admin and the seed command all go through here.

What lives here: slot availability, creating and editing bookings with a price snapshot, and
the confirm / reject / cancel transitions."""
from django.db import IntegrityError, transaction

from apps.catalogue.pricing import PlanTerms, quote, terms_for_user

from .models import BookedSlot, Booking
from .slots import FULL_DAY, SINGLE_SLOTS, SlotError, resolve_slot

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


def slot_choices(item, day):
    """What a customer can pick on this date for a service or package (None = any single slot).

    Speed items: the free slots. Full-day items: ['FULL_DAY'] if both slots are free, else nothing."""
    taken = taken_slots(day)
    free = [s for s in SINGLE_SLOTS if s not in taken]
    if item is not None and item.is_full_day:
        return [FULL_DAY] if len(free) == len(SINGLE_SLOTS) else []
    return free


def slot_for(item, requested):
    try:
        return resolve_slot(item, requested)
    except SlotError as exc:
        raise BookingError(str(exc), code="invalid_slot", field="slot") from exc


def ensure_slots_free(day, slot, exclude_booking_id=None):
    if BookedSlot.conflicts(day, slot, exclude_booking_id=exclude_booking_id):
        raise BookingError(SLOT_TAKEN, code="slot_taken", field="slot")


# -- Pricing -------------------------------------------------------------------


def price_booking(item, vehicle, addons, terms=None):
    try:
        return quote(item, vehicle, addons, terms=terms)
    except ValueError as exc:
        raise BookingError(str(exc), code="not_offered", field="vehicle_type") from exc


def _apply_quote(booking, q):
    booking.service_price = q.service_price
    booking.addons_price = q.addons_price
    booking.discount_amount = q.discount_amount
    booking.total_price = q.total


def _unique(addons):
    return list(dict.fromkeys(addons))  # drop repeats, keep order


def _one_item(service, package):
    if (service is None) == (package is None):
        raise BookingError("Choose a service or a package.", code="invalid_item", field="service_type")
    return service or package


# -- Create and edit -----------------------------------------------------------


def create_booking(
    *, vehicle_type, service_type=None, package=None, addons=(), slot=None,
    status=Booking.Status.PENDING, total_price=None, member=None, **fields,
):
    """Create a booking with its price snapshot. `fields` holds date, customer details, notes.

    member: a signed-in member whose plan prices apply (when their membership is in force).
    total_price overrides the catalogue total (staff agreeing a price by phone)."""
    if status not in (Booking.Status.PENDING, Booking.Status.CONFIRMED):
        raise BookingError("A new booking starts as pending or confirmed.", field="status")
    item = _one_item(service_type, package)
    addons = _unique(addons)
    slot = slot_for(item, slot)
    ensure_slots_free(fields["date"], slot)
    terms = terms_for_user(member)
    q = price_booking(item, vehicle_type, addons, terms)

    booking = Booking(
        service_type=service_type, package=package, vehicle_type=vehicle_type, member=member,
        plan=terms.plan if terms else None, slot=slot, status=status, **fields,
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

    Changing the service, package, vehicle or add-ons re-prices (with the plan the booking was
    made under). total_price, when given, sets the agreed total afterwards."""
    changes = dict(changes)
    if changes.get("service_type") is not None and changes.get("package") is not None:
        raise BookingError("Choose a service or a package, not both.", code="invalid_item", field="service_type")
    item_changed = "service_type" in changes or "package" in changes
    if item_changed:  # choosing one replaces the other
        service = changes.get("service_type", booking.service_type)
        package = changes.get("package", booking.package)
        if changes.get("service_type") is not None:
            package = None
        elif changes.get("package") is not None:
            service = None
        changes["service_type"], changes["package"] = service, package

    service = changes.get("service_type", booking.service_type)
    package = changes.get("package", booking.package)
    item = _one_item(service, package)
    vehicle = changes.get("vehicle_type", booking.vehicle_type)
    day = changes.get("date", booking.date)
    slot = slot_for(item, changes.get("slot", booking.slot))

    if booking.status == Booking.Status.CONFIRMED and (day, slot) != (booking.date, booking.slot):
        ensure_slots_free(day, slot, exclude_booking_id=booking.pk)

    new_addons = _unique(addons) if addons is not None else list(booking.addons.all())
    reprice = item_changed or "vehicle_type" in changes or addons is not None
    q = terms = None
    if reprice:
        terms = PlanTerms(booking.plan) if booking.plan_id else terms_for_user(booking.member)
        q = price_booking(item, vehicle, new_addons, terms)

    for name, value in changes.items():
        setattr(booking, name, value)
    booking.slot = slot
    if q is not None:
        _apply_quote(booking, q)
        booking.plan = terms.plan if terms else None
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