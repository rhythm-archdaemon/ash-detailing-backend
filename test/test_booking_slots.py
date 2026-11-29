import datetime
from decimal import Decimal

import pytest
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bookings.models import Booking, ServicePrice, ServiceType, VehicleType

URL = "/api/booking/"


@pytest.fixture(autouse=True)
def clear_throttle_cache():
    cache.clear()  # the create endpoint is rate-limited; don't let tests share a counter


@pytest.fixture
def catalog(db):
    vehicle = VehicleType.objects.create(name="SUV")
    half = ServiceType.objects.create(name="Interior", slots_required=1)
    full = ServiceType.objects.create(name="Full", slots_required=2)
    for service in (half, full):
        ServicePrice.objects.create(service_type=service, vehicle_type=vehicle, price=Decimal("100"))
    return half, full, vehicle


def day(offset=5):
    return timezone.localdate() + datetime.timedelta(days=offset)


def create(client, service, vehicle, d, **extra):
    body = {
        "date": d.isoformat(), "customer_name": "Sam", "customer_email": "s@example.com",
        "customer_phone": "+977 9800000000", "address": "x",
        "service_type": service.id, "vehicle_type": vehicle.id, **extra,
    }
    return client.post(URL, body, format="json")


def confirm(response):
    booking = Booking.objects.get(reference=response.data["reference"])
    booking.status = Booking.Status.CONFIRMED
    booking.save()
    return booking


def taken(client, d):
    return client.get(URL + "availability/", {"month": d.strftime("%Y-%m")}).json()["taken"]


def test_pending_requests_never_block(catalog):
    half, _, vehicle = catalog
    client, d = APIClient(), day()
    assert create(client, half, vehicle, d, slot="MORNING").status_code == 201
    assert create(client, half, vehicle, d, slot="MORNING").status_code == 201
    assert taken(client, d) == {}


def test_two_single_slot_bookings_can_share_a_day(catalog):
    half, _, vehicle = catalog
    client, d = APIClient(), day()
    confirm(create(client, half, vehicle, d, slot="MORNING"))
    confirm(create(client, half, vehicle, d, slot="AFTERNOON"))
    assert create(client, half, vehicle, d, slot="MORNING").status_code == 400
    assert create(client, half, vehicle, d, slot="AFTERNOON").status_code == 400


def test_full_day_service_blocks_both_slots(catalog):
    half, full, vehicle = catalog
    client, d = APIClient(), day()
    confirm(create(client, full, vehicle, d))
    assert set(taken(client, d)[d.isoformat()]) == {"MORNING", "AFTERNOON"}
    assert create(client, half, vehicle, d, slot="MORNING").status_code == 400
    assert create(client, half, vehicle, d, slot="AFTERNOON").status_code == 400


def test_single_slot_service_needs_a_slot(catalog):
    half, _, vehicle = catalog
    response = create(APIClient(), half, vehicle, day())
    assert response.status_code == 400
    assert "slot" in response.json()


def test_cannot_confirm_overlapping_bookings(catalog):
    half, full, vehicle = catalog
    client, d = APIClient(), day()
    morning = create(client, half, vehicle, d, slot="MORNING")
    full_day = create(client, full, vehicle, d)
    confirm(morning)
    with pytest.raises(IntegrityError), transaction.atomic():
        confirm(full_day)
    assert Booking.objects.get(reference=full_day.data["reference"]).status == Booking.Status.PENDING