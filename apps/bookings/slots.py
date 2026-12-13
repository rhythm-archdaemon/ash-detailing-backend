"""Time-slot vocabulary and rules. No database access, so models and services can both use it."""

MORNING, AFTERNOON, FULL_DAY = "MORNING", "AFTERNOON", "FULL_DAY"
SINGLE_SLOTS = (MORNING, AFTERNOON)
SLOT_CHOICES = [(MORNING, "Morning"), (AFTERNOON, "Afternoon")]
BOOKING_SLOT_CHOICES = [*SLOT_CHOICES, (FULL_DAY, "Full day")]


class SlotError(ValueError):
    """The requested slot doesn't suit the service."""


def occupied_slots(slot):
    """The single slots taken up by a booking with this slot value."""
    return SINGLE_SLOTS if slot == FULL_DAY else (slot,)


def resolve_slot(service, requested=None):
    """The slot a booking for this service really uses.

    Full-day services always take the whole day; the requested slot is ignored.
    Other services need a morning or afternoon slot."""
    if service.is_full_day:
        return FULL_DAY
    if requested not in SINGLE_SLOTS:
        raise SlotError("Choose a morning or afternoon slot for this service.")
    return requested
