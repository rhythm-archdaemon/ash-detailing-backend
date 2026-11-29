import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.booking.models import Booking, ServiceType, VehicleType
from apps.users.models import User


def make_booking(service, vehicle, date, status=Booking.Status.PENDING):
    return Booking.objects.create(
        date=date, status=status, customer_name="Sam", customer_email="s@example.com",
        customer_phone="+977 9800000000", address="x", service_type=service, vehicle_type=vehicle,
    )


@pytest.fixture
def booking(db):
    service = ServiceType.objects.create(name="Full")
    vehicle = VehicleType.objects.create(name="SUV")
    return make_booking(service, vehicle, timezone.localdate() + datetime.timedelta(days=3))


@pytest.fixture
def staff(db):
    return User.objects.create_user("staff", "staff@example.com", "pw12345!", is_staff=True)


def test_anonymous_is_sent_to_login(client):
    response = client.get(reverse("dashboard:home"))
    assert response.status_code == 302
    assert "/dashboard/login/" in response.url


def test_non_staff_is_forbidden(client, db):
    User.objects.create_user("cust", "c@example.com", "pw12345!")
    client.login(username="cust", password="pw12345!")
    assert client.get(reverse("dashboard:home")).status_code == 403


def test_staff_can_confirm_a_pending_booking(client, staff, booking):
    client.force_login(staff)
    client.post(reverse("dashboard:booking-confirm", args=[booking.pk]))
    booking.refresh_from_db()
    assert booking.status == Booking.Status.CONFIRMED


def test_cannot_confirm_a_date_that_is_already_taken(client, staff, booking):
    make_booking(booking.service_type, booking.vehicle_type, booking.date, Booking.Status.CONFIRMED)
    client.force_login(staff)
    client.post(reverse("dashboard:booking-confirm", args=[booking.pk]))
    booking.refresh_from_db()
    assert booking.status == Booking.Status.PENDING