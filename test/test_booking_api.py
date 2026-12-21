from decimal import Decimal

from apps.bookings.models import Booking
from apps.bookings.services import create_booking, transition_booking
from apps.catalogue.services import set_discount

from .conftest import booking_body, day

URL = "/api/booking/"


def confirmed(service, vehicle, when, **extra):
    booking = create_booking(
        service_type=service, vehicle_type=vehicle, date=when,
        customer_name="X", customer_phone="+61 400 000 000", address="y", **extra,
    )
    return transition_booking(booking.pk, "confirm")


def taken(client, when):
    return client.get(URL + "availability/", {"month": when.strftime("%Y-%m")}).json()["taken"]


def test_create_returns_reference_and_price(public_client, half, suv, pet_hair):
    body = booking_body(half, suv, slot="MORNING", addons=[pet_hair.pk])
    response = public_client.post(URL, body, format="json")
    assert response.status_code == 201
    data = response.json()
    assert data["status"] == "PENDING" and data["slot"] == "MORNING"
    assert Decimal(data["total_price"]) == Decimal("115")
    assert len(data["reference"]) == 8
    assert "admin_notes" not in data


def test_create_applies_discounts(public_client, half, suv):
    set_discount(half, Decimal("10"))
    data = public_client.post(URL, booking_body(half, suv, slot="MORNING"), format="json").json()
    assert Decimal(data["total_price"]) == Decimal("90.00")
    assert Decimal(data["discount_amount"]) == Decimal("10.00")


def test_price_on_request_has_no_total(public_client, quoted, suv):
    response = public_client.post(URL, booking_body(quoted, suv, slot="MORNING"), format="json")
    assert response.status_code == 201 and response.json()["total_price"] is None


def test_pending_requests_never_block(public_client, half, suv):
    body = booking_body(half, suv, slot="MORNING")
    assert public_client.post(URL, body, format="json").status_code == 201
    assert public_client.post(URL, body, format="json").status_code == 201
    assert taken(public_client, day()) == {}


def test_two_single_slot_bookings_can_share_a_day(public_client, half, suv):
    confirmed(half, suv, day(), slot="MORNING")
    confirmed(half, suv, day(), slot="AFTERNOON")
    for slot in ("MORNING", "AFTERNOON"):
        response = public_client.post(URL, booking_body(half, suv, slot=slot), format="json")
        assert response.status_code == 400 and "slot" in response.json()


def test_full_day_service_blocks_both_slots(public_client, half, full, suv):
    confirmed(full, suv, day())
    assert set(taken(public_client, day())[day().isoformat()]) == {"MORNING", "AFTERNOON"}
    for slot in ("MORNING", "AFTERNOON"):
        assert public_client.post(URL, booking_body(half, suv, slot=slot), format="json").status_code == 400


def test_full_day_booking_needs_both_slots_free(public_client, half, full, suv):
    confirmed(half, suv, day(), slot="MORNING")
    assert public_client.post(URL, booking_body(full, suv), format="json").status_code == 400


def test_full_day_service_needs_no_slot(public_client, full, suv):
    response = public_client.post(URL, booking_body(full, suv), format="json")
    assert response.status_code == 201 and response.json()["slot"] == "FULL_DAY"


def test_single_slot_service_needs_a_slot(public_client, half, suv):
    response = public_client.post(URL, booking_body(half, suv), format="json")
    assert response.status_code == 400 and "slot" in response.json()


def test_rejects_bad_requests(public_client, half, full, car, suv):
    def post(**changes):
        body = {**booking_body(half, suv, slot="MORNING"), **changes}
        return public_client.post(URL, body, format="json")

    assert post(date=day(0).isoformat()).status_code == 400  # needs a day's notice
    assert post(customer_email="").status_code == 400  # the public form requires email
    assert post(customer_phone="abc").status_code == 400
    assert public_client.post(URL, booking_body(full, car), format="json").status_code == 400


def test_inactive_service_cannot_be_booked(public_client, half, suv):
    half.is_active = False
    half.save()
    assert public_client.post(URL, booking_body(half, suv, slot="MORNING"), format="json").status_code == 400


def test_availability_for_one_date(public_client, half, suv):
    confirmed(half, suv, day(), slot="MORNING")
    data = public_client.get(URL + "availability/", {"date": day().isoformat()}).json()
    assert data["slots"] == {"MORNING": False, "AFTERNOON": True}
    assert data["full_day"] is False


def test_availability_validates_input(public_client):
    assert public_client.get(URL + "availability/").status_code == 400
    assert public_client.get(URL + "availability/", {"date": "nope"}).status_code == 400
    assert public_client.get(URL + "availability/", {"month": "2026-13"}).status_code == 400


def test_there_is_no_public_listing(public_client, half, suv):
    public_client.post(URL, booking_body(half, suv, slot="MORNING"), format="json")
    assert public_client.get(URL).status_code == 405
    assert Booking.objects.count() == 1


def test_booking_endpoint_is_throttled(public_client, half, suv):
    codes = [
        public_client.post(URL, booking_body(half, suv, slot="MORNING"), format="json").status_code
        for _ in range(11)
    ]
    assert codes[:10] == [201] * 10 and codes[10] == 429

def test_availability_offers_slot_choices(public_client, half, full, suv):
    confirmed(half, suv, day(), slot="MORNING")
    url, busy, free = URL + "availability/", day().isoformat(), day(9).isoformat()
    assert public_client.get(url, {"date": busy, "service": half.pk}).json()["choices"] == ["AFTERNOON"]
    assert public_client.get(url, {"date": busy, "service": full.pk}).json()["choices"] == []
    assert public_client.get(url, {"date": free, "service": full.pk}).json()["choices"] == ["FULL_DAY"]
    assert public_client.get(url, {"date": free, "service": half.pk}).json()["choices"] == ["MORNING", "AFTERNOON"]
