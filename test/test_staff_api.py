from decimal import Decimal

from rest_framework.test import APIClient

from apps.bookings.models import Booking
from apps.bookings.services import create_booking, transition_booking

from .conftest import day

BASE = "/api/staff/"
CUSTOMER = {"customer_name": "Sam", "customer_phone": "+61 400 000 000", "address": "1 Hunter St"}


def make(service, vehicle, when=None, **extra):
    return create_booking(
        service_type=service, vehicle_type=vehicle, date=when or day(), **{**CUSTOMER, **extra}
    )


def payload(service, vehicle, **extra):
    return {
        "date": day().isoformat(), "service_type": service.pk, "vehicle_type": vehicle.pk,
        **CUSTOMER, **extra,
    }


# -- Authentication -----------------------------------------------------------


def test_anonymous_is_refused(public_client):
    for path in ("bookings/", "dashboard/", "auth/me/"):
        assert public_client.get(BASE + path).status_code == 403


def test_non_staff_cannot_log_in(db):
    from apps.users.models import User

    User.objects.create_user("cust", "c@example.com", "pw12345!")
    response = APIClient().post(BASE + "auth/login/", {"username": "cust", "password": "pw12345!"})
    assert response.status_code == 400


def test_wrong_password_gives_the_same_message(staff):
    response = APIClient().post(BASE + "auth/login/", {"username": "staff", "password": "nope"})
    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid username or password."}


def test_staff_can_log_in_use_the_api_and_log_out(staff, half, suv):
    make(half, suv, slot="MORNING")
    client = APIClient()
    login = client.post(BASE + "auth/login/", {"username": "staff", "password": "pw12345!"})
    assert login.status_code == 200 and login.json()["username"] == "staff"
    assert client.get(BASE + "auth/me/").json()["email"] == "staff@example.com"
    assert client.get(BASE + "bookings/").json()["count"] == 1
    assert client.post(BASE + "auth/logout/").status_code == 204
    assert client.get(BASE + "bookings/").status_code == 403


def test_login_and_writes_need_a_csrf_token_in_a_browser(staff):
    client = APIClient(enforce_csrf_checks=True)
    creds = {"username": "staff", "password": "pw12345!"}
    assert client.post(BASE + "auth/login/", creds).status_code == 403  # no token

    token = client.get(BASE + "auth/csrf/").json()["csrfToken"]
    assert token
    login = client.post(BASE + "auth/login/", creds, headers={"X-CSRFToken": token})
    assert login.status_code == 200

    # After login Django rotates the token, so fetch the current one again.
    token = client.get(BASE + "auth/csrf/").json()["csrfToken"]
    assert client.post(BASE + "auth/logout/").status_code == 403
    assert client.post(BASE + "auth/logout/", headers={"X-CSRFToken": token}).status_code == 204


def test_login_is_throttled(staff):
    client = APIClient()
    codes = [
        client.post(BASE + "auth/login/", {"username": "staff", "password": "x"}).status_code
        for _ in range(11)
    ]
    assert codes[-1] == 429


# -- Reading ------------------------------------------------------------------


def test_list_filters_and_search(staff_client, half, suv):
    a = make(half, suv, day(3), slot="MORNING", customer_name="Priya Sharma")
    make(half, suv, day(6), slot="MORNING", customer_name="Omar Khan")
    transition_booking(a.pk, "confirm")

    def count(**params):
        return staff_client.get(BASE + "bookings/", params).json()["count"]

    assert count() == 2
    assert count(status="CONFIRMED") == 1
    assert count(q="priya") == 1 and count(q=a.reference.lower()) == 1
    assert count(date_from=day(5).isoformat()) == 1
    assert count(date_to=day(4).isoformat()) == 1
    assert count(status="bogus") == 2  # ignored, not an error
    dates = [b["date"] for b in staff_client.get(BASE + "bookings/", {"ordering": "date"}).json()["results"]]
    assert dates == sorted(dates)


def test_detail_shows_conflicts_and_same_day_bookings(staff_client, half, suv):
    first = make(half, suv, slot="MORNING")
    second = make(half, suv, slot="MORNING")
    transition_booking(first.pk, "confirm")
    data = staff_client.get(f"{BASE}bookings/{second.pk}/").json()
    assert data["slot_conflict"] is True
    assert [b["reference"] for b in data["same_date"]] == [first.reference]
    assert data["admin_notes"] == ""
    assert staff_client.get(f"{BASE}bookings/{first.pk}/").json()["slot_conflict"] is False


# -- Transitions --------------------------------------------------------------


def test_confirm_reject_cancel(staff_client, half, suv):
    booking = make(half, suv, slot="MORNING")
    url = f"{BASE}bookings/{booking.pk}/"
    assert staff_client.post(url + "confirm/").json()["status"] == "CONFIRMED"
    assert staff_client.post(url + "cancel/").json()["status"] == "CANCELLED"

    other = make(half, suv, slot="MORNING")
    assert staff_client.post(f"{BASE}bookings/{other.pk}/reject/").json()["status"] == "REJECTED"


def test_wrong_status_is_a_conflict(staff_client, half, suv):
    booking = make(half, suv, slot="MORNING")
    response = staff_client.post(f"{BASE}bookings/{booking.pk}/cancel/")  # pending can't be cancelled
    assert response.status_code == 409 and response.json()["code"] == "wrong_status"


def test_confirming_an_overlap_returns_409(staff_client, half, full, suv):
    morning, whole_day = make(half, suv, slot="MORNING"), make(full, suv)
    assert staff_client.post(f"{BASE}bookings/{morning.pk}/confirm/").status_code == 200
    response = staff_client.post(f"{BASE}bookings/{whole_day.pk}/confirm/")
    assert response.status_code == 409 and response.json()["code"] == "slot_taken"
    whole_day.refresh_from_db()
    assert whole_day.status == Booking.Status.PENDING


def test_internal_notes(staff_client, half, suv):
    booking = make(half, suv, slot="MORNING")
    response = staff_client.patch(
        f"{BASE}bookings/{booking.pk}/notes/", {"admin_notes": "Prefers calls"}, format="json"
    )
    assert response.json()["admin_notes"] == "Prefers calls"
    booking.refresh_from_db()
    assert booking.admin_notes == "Prefers calls"


# -- Create and edit ----------------------------------------------------------


def test_staff_create_defaults_to_confirmed_and_prices_it(staff_client, half, suv, pet_hair):
    response = staff_client.post(
        BASE + "bookings/", payload(half, suv, slot="AFTERNOON", addons=[pet_hair.pk]), format="json"
    )
    assert response.status_code == 201, response.content
    data = response.json()
    assert data["status"] == "CONFIRMED" and data["customer_email"] == ""
    assert Decimal(data["total_price"]) == Decimal("115")
    assert [a["name"] for a in data["addons"]] == ["Pet hair"]
    assert Booking.objects.get().slots.count() == 1


def test_staff_create_can_be_pending_with_an_agreed_price(staff_client, half, suv):
    body = payload(half, suv, slot="MORNING", status="PENDING", total_price="85.00")
    data = staff_client.post(BASE + "bookings/", body, format="json").json()
    assert data["status"] == "PENDING" and Decimal(data["total_price"]) == Decimal("85.00")


def test_staff_create_refuses_a_taken_slot(staff_client, half, suv):
    make(half, suv, slot="MORNING", status=Booking.Status.CONFIRMED)
    response = staff_client.post(BASE + "bookings/", payload(half, suv, slot="MORNING"), format="json")
    assert response.status_code == 400 and "slot" in response.json()


def test_staff_may_book_for_today(staff_client, half, suv):
    body = payload(half, suv, slot="MORNING", date=day(0).isoformat())
    assert staff_client.post(BASE + "bookings/", body, format="json").status_code == 201


def test_staff_cannot_choose_a_retired_service(staff_client, half, suv):
    half.is_active = False
    half.save()
    response = staff_client.post(BASE + "bookings/", payload(half, suv, slot="MORNING"), format="json")
    assert response.status_code == 400 and "service_type" in response.json()


def test_edit_details_without_touching_the_price(staff_client, half, suv):
    booking = make(half, suv, slot="MORNING", total_price=Decimal("90"))
    response = staff_client.patch(
        f"{BASE}bookings/{booking.pk}/", {"customer_name": "Alex"}, format="json"
    )
    assert response.status_code == 200
    data = response.json()
    assert data["customer_name"] == "Alex" and Decimal(data["total_price"]) == Decimal("90")


def test_edit_service_reprices_and_changes_the_slot(staff_client, half, full, suv):
    booking = make(half, suv, slot="MORNING", status=Booking.Status.CONFIRMED)
    data = staff_client.patch(
        f"{BASE}bookings/{booking.pk}/", {"service_type": full.pk}, format="json"
    ).json()
    assert data["slot"] == "FULL_DAY" and Decimal(data["total_price"]) == Decimal("200")
    assert booking.slots.count() == 2


def test_edit_cannot_change_status(staff_client, half, suv):
    booking = make(half, suv, slot="MORNING")
    response = staff_client.patch(
        f"{BASE}bookings/{booking.pk}/", {"status": "CONFIRMED"}, format="json"
    )
    assert response.status_code == 400 and "status" in response.json()


def test_edit_refuses_a_taken_slot(staff_client, half, suv):
    make(half, suv, slot="MORNING", status=Booking.Status.CONFIRMED)
    mine = make(half, suv, slot="AFTERNOON", status=Booking.Status.CONFIRMED)
    response = staff_client.patch(f"{BASE}bookings/{mine.pk}/", {"slot": "MORNING"}, format="json")
    assert response.status_code == 400 and "slot" in response.json()
    mine.refresh_from_db()
    assert mine.slot == "AFTERNOON"


def test_there_is_no_delete(staff_client, half, suv):
    booking = make(half, suv, slot="MORNING")
    assert staff_client.delete(f"{BASE}bookings/{booking.pk}/").status_code == 405


# -- Dashboard ----------------------------------------------------------------


def test_dashboard_summary(staff_client, half, suv):
    pending = make(half, suv, day(3), slot="MORNING")
    sure = make(half, suv, day(3), slot="AFTERNOON")
    transition_booking(sure.pk, "confirm")
    todays = make(half, suv, day(0), slot="MORNING")
    transition_booking(todays.pk, "confirm")
    assert pending.status == "PENDING"

    data = staff_client.get(BASE + "dashboard/", {"range": 7}).json()
    assert data["pending_count"] == 1
    assert data["upcoming_count"] == 2 and data["today_count"] == 1
    assert data["range_days"] == 7 and len(data["chart"]["labels"]) == 7
    assert data["period_total"] == 3 and data["period_confirmed"] == 2
    assert sum(data["chart"]["total"]) == 3


def test_dashboard_range_falls_back(staff_client):
    assert staff_client.get(BASE + "dashboard/", {"range": 12}).json()["range_days"] == 30
    assert staff_client.get(BASE + "dashboard/", {"range": "x"}).json()["range_days"] == 30
