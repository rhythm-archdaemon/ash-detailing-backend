from decimal import Decimal

import pytest
from django.urls import reverse

from apps.bookings.models import ServiceType, VehicleType
from apps.users.models import User


@pytest.fixture
def staff(db):
    return User.objects.create_user("staff", "staff@example.com", "pw12345!", is_staff=True)


@pytest.fixture
def suv(db):
    return VehicleType.objects.create(name="SUV")


@pytest.fixture
def car(db):
    return VehicleType.objects.create(name="Car")


def service_data(suv, car, **overrides):
    data = {
        "name": "Full Detailing", "summary": "", "display_order": 0, "is_active": "on",
        "inclusions_text": "- Hand wash\n\nVacuum\n",
        f"price_{suv.pk}": "120.00", f"price_{car.pk}": "",
    }
    data.update(overrides)
    return data


def test_non_staff_cannot_open_catalogue(client, db):
    User.objects.create_user("cust", "c@example.com", "pw12345!")
    client.login(username="cust", password="pw12345!")
    assert client.get(reverse("dashboard:service-list")).status_code == 403


def test_create_service_saves_bullets_and_prices(client, staff, suv, car):
    client.force_login(staff)
    response = client.post(reverse("dashboard:service-create"), service_data(suv, car))
    assert response.status_code == 302

    service = ServiceType.objects.get(name="Full Detailing")
    assert list(service.inclusions.values_list("text", flat=True)) == ["Hand wash", "Vacuum"]
    price = service.prices.get()  # only the SUV price was filled in
    assert (price.vehicle_type, price.price) == (suv, Decimal("120.00"))


def test_editing_replaces_bullets_and_removes_blank_prices(client, staff, suv, car):
    client.force_login(staff)
    client.post(reverse("dashboard:service-create"), service_data(suv, car))
    service = ServiceType.objects.get()

    client.post(
        reverse("dashboard:service-edit", args=[service.pk]),
        service_data(suv, car, inclusions_text="Only one", **{f"price_{suv.pk}": "", f"price_{car.pk}": "90"}),
    )
    assert list(service.inclusions.values_list("text", flat=True)) == ["Only one"]
    assert service.prices.get().vehicle_type == car


def test_active_service_needs_a_price_or_price_on_request(client, staff, suv, car):
    client.force_login(staff)
    blank = service_data(suv, car, **{f"price_{suv.pk}": ""})

    assert client.post(reverse("dashboard:service-create"), blank).status_code == 200  # form re-shown
    assert not ServiceType.objects.exists()

    blank["price_on_request"] = "on"
    assert client.post(reverse("dashboard:service-create"), blank).status_code == 302
    assert ServiceType.objects.get().price_on_request is True


def test_toggle_deactivates_instead_of_deleting(client, staff, suv):
    client.force_login(staff)
    client.post(reverse("dashboard:vehicle-toggle", args=[suv.pk]))
    suv.refresh_from_db()
    assert suv.is_active is False