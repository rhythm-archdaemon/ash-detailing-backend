from decimal import Decimal

from apps.bookings.models import Booking
from apps.catalogue.pricing import quote, terms_for_user
from apps.catalogue.services import set_discount

from .conftest import booking_body, join


def price_of(client, service, vehicle):
    data = client.get("/api/catalogue/options/").json()
    entry = next(s for s in data["service_types"] if s["id"] == service.pk)
    price = next(p["final_price"] for p in entry["prices"] if p["vehicle_type"] == vehicle.pk)
    return price, data["member_pricing"]


def test_member_prices_start_only_after_staff_activate(
    public_client, member_client, staff_client, gold, half, suv, car
):
    assert price_of(member_client, half, suv) == ("100.00", False)
    created = member_client.post("/api/membership/subscribe/", {"plan": gold.pk}, format="json")
    assert created.status_code == 201 and created.json()["status"] == "PENDING"
    assert price_of(member_client, half, suv) == ("100.00", False)  # not paid yet

    activate = f"/api/membership/manage/memberships/{created.json()['id']}/activate/"
    assert staff_client.post(activate).status_code == 200
    assert price_of(member_client, half, suv) == ("50.00", True)  # the plan's set price
    assert price_of(member_client, half, car) == ("72.00", True)  # 10% off the $80 list price
    assert price_of(public_client, half, suv) == ("100.00", False)  # guests still pay list


def test_discounts_still_apply_on_top_of_member_prices(member, gold, half, suv):
    join(gold, member)
    set_discount(half, Decimal("10"))
    q = quote(half, suv, [], terms=terms_for_user(member))
    assert q.service_price == Decimal("45.00") and q.discount_amount == Decimal("55.00")


def test_member_booking_is_priced_on_the_plan_and_remembers_it(member_client, member, gold, half, suv):
    join(gold, member)
    data = member_client.post("/api/booking/", booking_body(half, suv, slot="MORNING"), format="json").json()
    assert Decimal(data["total_price"]) == Decimal("50.00") and data["member_pricing"] is True
    assert Booking.objects.get().plan == gold


def test_only_signed_in_members_can_subscribe_and_not_twice(public_client, member_client, gold):
    assert public_client.post("/api/membership/subscribe/", {"plan": gold.pk}, format="json").status_code == 403
    assert member_client.post("/api/membership/subscribe/", {"plan": gold.pk}, format="json").status_code == 201
    again = member_client.post("/api/membership/subscribe/", {"plan": gold.pk}, format="json")
    assert again.status_code == 409 and again.json()["code"] == "already_requested"


def test_cancelling_keeps_benefits_until_the_paid_period_ends(member_client, member, gold):
    join(gold, member)
    data = member_client.post("/api/membership/cancel/").json()
    assert data["status"] == "CANCELLED" and data["in_force"] is True