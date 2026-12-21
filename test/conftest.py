import datetime
import io
from decimal import Decimal

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from apps.catalogue.models import (
    AddOn,
    MembershipPlan,
    PlanPrice,
    ServicePrice,
    ServiceType,
    VehicleType,
)
from apps.memberships.services import activate_membership, request_membership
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
def member(db):
    return User.objects.create_user(
        "member@example.com", "member@example.com", "pw12345!", first_name="Mia", last_name="Lee"
    )


@pytest.fixture
def member_client(member):
    client = APIClient()
    client.force_authenticate(member)
    return client


@pytest.fixture
def suv(db):
    return VehicleType.objects.create(name="SUV", display_order=1)


@pytest.fixture
def car(db):
    return VehicleType.objects.create(name="Car", display_order=0)


@pytest.fixture
def half(db, suv, car):
    """A speed (half-day) service: SUV $100, Car $80."""
    service = ServiceType.objects.create(name="Interior", kind=ServiceType.Kind.SPEED, display_order=0)
    ServicePrice.objects.create(service_type=service, vehicle_type=suv, price=Decimal("100"))
    ServicePrice.objects.create(service_type=service, vehicle_type=car, price=Decimal("80"))
    return service


@pytest.fixture
def full(db, suv):
    """A full-day service: SUV $200."""
    service = ServiceType.objects.create(name="Full Detail", kind=ServiceType.Kind.FULL, display_order=1)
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


@pytest.fixture
def gold(db, half, suv):
    """$34/month, 10% off everything, and the Interior service for $50 on an SUV."""
    plan = MembershipPlan.objects.create(
        name="Gold", price=Decimal("34"), default_discount_percent=Decimal("10")
    )
    PlanPrice.objects.create(plan=plan, service_type=half, vehicle_type=suv, price=Decimal("50"))
    return plan


def join(plan, user):
    """Give a member an active membership on this plan."""
    return activate_membership(request_membership(user, plan))


def png(name="x.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10), "red").save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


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