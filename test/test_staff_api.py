import pytest
from rest_framework.test import APIClient

from apps.bookings.models import Booking, ServiceType, VehicleType
from apps.users.models import User


@pytest.fixture
def staff(db):
    return User.objects.create_user("staff", "staff@example.com", "pw12345!", is_staff=True)


@pytest.fixture
def pending(db):
    service = ServiceType.objects.create(name="Full")
    vehicle = VehicleType.objects.create(name="SUV")

    def make(date="2026-12-20"):
        return Booking.objects.create(
            date=date, customer_name="Sam", customer_phone="+977 9800000000", address="x",
            service_type=service, vehicle_type=vehicle,
        )

    return make


def test_anonymous_is_refused(db):
    assert APIClient().get("/api/staff/bookings/").status_code == 403


def test_non_staff_cannot_log_in(db):
    User.objects.create_user("cust", "c@example.com", "pw12345!")
    response = APIClient().post("/api/staff/auth/login/", {"username": "cust", "password": "pw12345!"})
    assert response.status_code == 400


def test_staff_can_log_in_and_list_bookings(staff, pending):
    pending()
    client = APIClient()
    assert client.post("/api/staff/auth/login/", {"username": "staff", "password": "pw12345!"}).status_code == 200
    assert client.get("/api/staff/bookings/").json()["count"] == 1


def test_confirm_moves_the_status(staff, pending):
    booking = pending()
    client = APIClient()
    client.force_authenticate(staff)
    response = client.post(f"/api/staff/bookings/{booking.pk}/confirm/")
    assert response.status_code == 200 and response.json()["status"] == "CONFIRMED"


def test_confirming_an_overlap_returns_409(staff, pending):
    first, second = pending(), pending()
    client = APIClient()
    client.force_authenticate(staff)
    assert client.post(f"/api/staff/bookings/{first.pk}/confirm/").status_code == 200
    response = client.post(f"/api/staff/bookings/{second.pk}/confirm/")
    assert response.status_code == 409 and response.json()["code"] == "slot_taken"
    second.refresh_from_db()
    assert second.status == Booking.Status.PENDING