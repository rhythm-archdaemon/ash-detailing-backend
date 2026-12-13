import datetime
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from apps.bookings.models import BookedSlot, Booking
from apps.bookings.services import (
    BookingError,
    create_booking,
    transition_booking,
    update_booking,
)
from apps.bookings.slots import FULL_DAY

from .conftest import day

CUSTOMER = {
    "customer_name": "Sam", "customer_phone": "+61 400 000 000", "address": "1 Hunter St",
}


def make(service, vehicle, when=None, **extra):
    return create_booking(
        service_type=service, vehicle_type=vehicle, date=when or day(), **{**CUSTOMER, **extra}
    )


def test_create_snapshots_prices_and_slot(half, suv, pet_hair):
    booking = make(half, suv, slot="MORNING", addons=[pet_hair, pet_hair])
    assert booking.status == Booking.Status.PENDING
    assert (booking.service_price, booking.addons_price, booking.total_price) == (
        Decimal("100"), Decimal("15"), Decimal("115"),
    )
    assert booking.addons.count() == 1  # duplicates dropped
    assert booking.slot == "MORNING"
    assert not BookedSlot.objects.exists()  # pending holds nothing


def test_full_day_service_gets_full_day_slot(full, suv):
    assert make(full, suv).slot == FULL_DAY


def test_single_service_needs_a_slot(half, suv):
    with pytest.raises(BookingError) as exc:
        make(half, suv)
    assert exc.value.field == "slot"


def test_unpriced_vehicle_is_refused(full, car):
    with pytest.raises(BookingError) as exc:
        make(full, car)
    assert exc.value.field == "vehicle_type"


def test_confirmed_booking_holds_its_slots(full, suv):
    booking = make(full, suv, status=Booking.Status.CONFIRMED)
    assert set(booking.slots.values_list("slot", flat=True)) == {"MORNING", "AFTERNOON"}


def test_cannot_create_on_a_taken_slot(half, full, suv):
    make(half, suv, slot="MORNING", status=Booking.Status.CONFIRMED)
    with pytest.raises(BookingError) as exc:
        make(half, suv, slot="MORNING")
    assert exc.value.code == "slot_taken"
    make(half, suv, slot="AFTERNOON")  # the other half is free
    with pytest.raises(BookingError):
        make(full, suv)  # but a full day needs both


def test_total_price_override(half, suv):
    assert make(half, suv, slot="MORNING", total_price=Decimal("90")).total_price == Decimal("90")


def test_confirm_reject_cancel_rules(half, suv):
    pending = make(half, suv, slot="MORNING")
    assert transition_booking(pending.pk, "confirm").status == "CONFIRMED"
    assert BookedSlot.objects.count() == 1
    assert transition_booking(pending.pk, "cancel").status == "CANCELLED"
    assert BookedSlot.objects.count() == 0  # cancelling frees the slot

    with pytest.raises(BookingError) as exc:
        transition_booking(pending.pk, "confirm")  # already cancelled
    assert exc.value.code == "wrong_status"

    other = make(half, suv, slot="MORNING")
    assert transition_booking(other.pk, "reject").status == "REJECTED"


def test_cannot_confirm_an_overlapping_booking(half, full, suv):
    morning = make(half, suv, slot="MORNING")
    whole_day = make(full, suv)
    transition_booking(morning.pk, "confirm")
    with pytest.raises(BookingError) as exc:
        transition_booking(whole_day.pk, "confirm")
    assert exc.value.code == "slot_taken"
    whole_day.refresh_from_db()
    assert whole_day.status == Booking.Status.PENDING


def test_database_constraint_is_the_final_guard(half, suv):
    first = make(half, suv, slot="MORNING", status=Booking.Status.CONFIRMED)
    rival = make(half, suv, slot="AFTERNOON")
    rival.slot = "MORNING"  # sneak past the service layer
    rival.status = Booking.Status.CONFIRMED
    with pytest.raises(IntegrityError), transaction.atomic():
        rival.save()
    assert first.slots.count() == 1


def test_update_reprices_when_service_changes(half, full, suv):
    booking = make(half, suv, slot="MORNING")
    update_booking(booking, {"service_type": full})
    booking.refresh_from_db()
    assert booking.total_price == Decimal("200")
    assert booking.slot == FULL_DAY


def test_update_keeps_price_when_only_details_change(half, suv):
    booking = make(half, suv, slot="MORNING", total_price=Decimal("90"))
    update_booking(booking, {"customer_name": "Alex"})
    booking.refresh_from_db()
    assert (booking.customer_name, booking.total_price) == ("Alex", Decimal("90"))


def test_moving_a_confirmed_booking_checks_the_new_slot(half, suv):
    make(half, suv, slot="MORNING", status=Booking.Status.CONFIRMED)
    mine = make(half, suv, slot="AFTERNOON", status=Booking.Status.CONFIRMED)
    with pytest.raises(BookingError):
        update_booking(mine, {"slot": "MORNING"})
    update_booking(mine, {"date": day(9)})  # a free day is fine
    assert list(mine.slots.values_list("date", flat=True)) == [day(9)]


def test_moving_a_confirmed_booking_onto_itself_is_fine(half, suv):
    mine = make(half, suv, slot="MORNING", status=Booking.Status.CONFIRMED)
    update_booking(mine, {"date": mine.date, "slot": "MORNING", "notes": "x"})
    assert mine.slots.count() == 1


def test_references_are_unique_and_short(half, suv):
    refs = {make(half, suv, slot="MORNING", when=day(i + 1)).reference for i in range(5)}
    assert len(refs) == 5 and all(len(r) == 8 for r in refs)


def test_past_date_helper_sanity():
    assert day(-1) < datetime.date.today() + datetime.timedelta(days=1)
