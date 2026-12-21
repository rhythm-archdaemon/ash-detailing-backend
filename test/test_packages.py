from decimal import Decimal

from apps.catalogue.models import ServicePrice, ServiceType

from .conftest import day

MANAGE = "/api/catalogue/manage/packages/"


def make_package(staff_client, half, suv, pet_hair):
    exterior = ServiceType.objects.create(name="Exterior", kind="SPEED")
    ServicePrice.objects.create(service_type=exterior, vehicle_type=suv, price=Decimal("120"))
    body = {
        "name": "Ultimate", "services": [half.pk, exterior.pk],
        "addons": [pet_hair.pk], "bundle_discount_percent": "10",
    }
    return staff_client.post(MANAGE, body, format="json")


def test_package_prices_and_slots(staff_client, half, suv, pet_hair):
    created = make_package(staff_client, half, suv, pet_hair)
    assert created.status_code == 201, created.content
    data = created.json()
    assert data["slots_required"] == 2  # two half-day services fill the day
    # 100 + 120 + 15 = 235 list, then 10% off the bundle
    assert data["prices"] == [{"vehicle_type": suv.pk, "price": "235.00", "final_price": "211.50"}]


def test_booking_a_package_takes_the_full_day(public_client, staff_client, half, suv, pet_hair):
    package_id = make_package(staff_client, half, suv, pet_hair).json()["id"]
    body = {
        "date": day().isoformat(), "customer_name": "Sam", "customer_email": "s@example.com",
        "customer_phone": "+61 400 000 000", "address": "1 Hunter St",
        "package": package_id, "vehicle_type": suv.pk,
    }
    response = public_client.post("/api/booking/", body, format="json")
    assert response.status_code == 201, response.content
    assert response.json()["slot"] == "FULL_DAY"
    assert Decimal(response.json()["total_price"]) == Decimal("211.50")
    both = {**body, "service_type": half.pk}
    assert public_client.post("/api/booking/", both, format="json").status_code == 400


def test_packages_are_hidden_for_vehicles_they_dont_cover(public_client, staff_client, half, suv, car, pet_hair):
    make_package(staff_client, half, suv, pet_hair)
    assert len(public_client.get("/api/catalogue/packages/", {"vehicle_type": suv.pk}).json()) == 1
    assert public_client.get("/api/catalogue/packages/", {"vehicle_type": car.pk}).json() == []


def test_quoted_services_cannot_join_a_package(staff_client, quoted):
    response = staff_client.post(MANAGE, {"name": "Mystery", "services": [quoted.pk]}, format="json")
    assert response.status_code == 400 and "services" in response.json()