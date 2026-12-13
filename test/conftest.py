import datetime
from decimal import Decimal

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.catalogue.models import AddOn, ServicePrice, ServiceType, VehicleType
from apps.users.models import User


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()  # throttle counters live in the cache; don't let tests share them


@pytest.fixture
def staff(db):
    return User.objects.create_user("staff", "staff@example.com", "pw12345!", is_staff=True)


@pytest.fixture
def staff_client(staff):
    client = APIClient()
    client.force_authenticate(staff)
    return client


@pytest.fixture
def public_client():
    return APIClient()


@pytest.fixture
def suv(db):
    return VehicleType.objects.create(name="SUV", display_order=1)


@pytest.fixture
def car(db):
    return VehicleType.objects.create(name="Car", display_order=0)


@pytest.fixture
def half(db, suv, car):
    """A one-slot service: SUV $100, Car $80."""
    service = ServiceType.objects.create(name="Interior", slots_required=1, display_order=0)
    ServicePrice.objects.create(service_type=service, vehicle_type=suv, price=Decimal("100"))
    ServicePrice.objects.create(service_type=service, vehicle_type=car, price=Decimal("80"))
    return service


@pytest.fixture
def full(db, suv):
    """A full-day service: SUV $200."""
    service = ServiceType.objects.create(name="Full Detail", slots_required=2, display_order=1)
    ServicePrice.objects.create(service_type=service, vehicle_type=suv, price=Decimal("200"))
    return service


@pytest.fixture
def quoted(db):
    return ServiceType.objects.create(name="Not sure", price_on_request=True, display_order=9)


@pytest.fixture
def pet_hair(db):
    return AddOn.objects.create(name="Pet hair", price=Decimal("15"))


@pytest.fixture
def shampoo(db):
    return AddOn.objects.create(name="Shampoo", price=Decimal("30"))


def day(offset=5):
    return timezone.localdate() + datetime.timedelta(days=offset)


def booking_body(service, vehicle, when=None, **extra):
    """A valid public booking request."""
    return {
        "date": (when or day()).isoformat(),
        "customer_name": "Sam",
        "customer_email": "s@example.com",
        "customer_phone": "+61 400 000 000",
        "address": "1 Hunter St",
        "service_type": service.pk,
        "vehicle_type": vehicle.pk,
        **extra,
    }
