import pytest

from apps.bookings.slots import FULL_DAY, SlotError, occupied_slots, resolve_slot


def test_occupied_slots():
    assert occupied_slots("MORNING") == ("MORNING",)
    assert occupied_slots(FULL_DAY) == ("MORNING", "AFTERNOON")


def test_full_day_service_ignores_requested_slot(full):
    assert resolve_slot(full, None) == FULL_DAY
    assert resolve_slot(full, "MORNING") == FULL_DAY


def test_single_slot_service_needs_morning_or_afternoon(half):
    assert resolve_slot(half, "AFTERNOON") == "AFTERNOON"
    for bad in (None, "", FULL_DAY, "EVENING"):
        with pytest.raises(SlotError):
            resolve_slot(half, bad)
