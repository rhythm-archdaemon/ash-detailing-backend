import io
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image

from apps.catalogue.models import AddOn, ServiceType, VehicleType

MANAGE = "/api/catalogue/manage/"


def png(size=(10, 10)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "red").save(buffer, "PNG")
    return SimpleUploadedFile("x.png", buffer.getvalue(), content_type="image/png")


# -- Public -------------------------------------------------------------------


def test_options_lists_only_active_things(public_client, half, full, suv, car, pet_hair):
    full.is_active = False
    full.save()
    car.is_active = False
    car.save()
    data = public_client.get("/api/catalogue/options/").json()
    assert [s["name"] for s in data["service_types"]] == ["Interior"]
    assert [v["name"] for v in data["vehicle_types"]] == ["SUV"]
    assert [a["name"] for a in data["addons"]] == ["Pet hair"]
    prices = data["service_types"][0]["prices"]
    assert [p["vehicle_type"] for p in prices] == [suv.pk]  # inactive vehicle hidden


def test_options_shows_final_prices_and_slots(public_client, half, pet_hair):
    from apps.catalogue.services import set_discount

    set_discount(half, Decimal("10"))
    set_discount(pet_hair, Decimal("20"))
    data = public_client.get("/api/catalogue/options/").json()
    service = data["service_types"][0]
    assert service["slots_required"] == 1
    assert service["discount_percent"] == "10.00"
    assert {p["final_price"] for p in service["prices"]} == {"90.00", "72.00"}
    assert data["addons"][0]["final_price"] == "12.00"


def test_old_options_url_still_works(public_client, half):
    assert public_client.get("/api/booking/options/").status_code == 200


# -- Manage -------------------------------------------------------------------


def test_manage_endpoints_are_staff_only(public_client, half):
    assert public_client.get(MANAGE + "services/").status_code == 403
    assert public_client.post(MANAGE + "vehicle-types/", {"name": "Van"}).status_code == 403


def test_staff_can_create_a_service_with_everything(staff_client, suv, car):
    response = staff_client.post(
        MANAGE + "services/",
        {
            "name": "Full Detailing", "slots_required": 2,
            "inclusions": ["- keep dash", "Vacuum", "  "],
            "prices": [{"vehicle_type": suv.pk, "price": "120.00"}, {"vehicle_type": car.pk, "price": None}],
            "discount": {"percent": "10", "is_active": True},
        },
        format="json",
    )
    assert response.status_code == 201, response.content
    data = response.json()
    assert data["inclusions"] == ["- keep dash", "Vacuum"]
    assert data["prices"] == [{"vehicle_type": suv.pk, "price": "120.00", "final_price": "108.00"}]
    assert data["discount"] == {"percent": "10.00", "is_active": True}
    assert ServiceType.objects.get().is_full_day


def test_active_service_needs_a_price_or_price_on_request(staff_client, suv):
    body = {"name": "Nothing", "prices": []}
    response = staff_client.post(MANAGE + "services/", body, format="json")
    assert response.status_code == 400 and "prices" in response.json()
    body["price_on_request"] = True
    assert staff_client.post(MANAGE + "services/", body, format="json").status_code == 201


def test_patch_changes_only_what_is_sent(staff_client, half, suv, car):
    response = staff_client.patch(
        f"{MANAGE}services/{half.pk}/",
        {"prices": [{"vehicle_type": car.pk, "price": "70"}], "is_active": False},
        format="json",
    )
    assert response.status_code == 200
    data = response.json()
    assert data["is_active"] is False
    assert {p["vehicle_type"]: p["price"] for p in data["prices"]} == {
        car.pk: "70.00", suv.pk: "100.00",
    }  # the SUV price was not listed, so it is untouched


def test_duplicate_vehicle_in_prices_is_refused(staff_client, suv):
    body = {"name": "X", "prices": [{"vehicle_type": suv.pk, "price": 1}, {"vehicle_type": suv.pk, "price": 2}]}
    assert staff_client.post(MANAGE + "services/", body, format="json").status_code == 400


def test_there_is_no_delete(staff_client, half):
    assert staff_client.delete(f"{MANAGE}services/{half.pk}/").status_code == 405


def test_vehicle_types_and_addons_with_discount(staff_client):
    assert staff_client.post(MANAGE + "vehicle-types/", {"name": "Van"}).status_code == 201
    assert VehicleType.objects.filter(name="Van").exists()

    response = staff_client.post(
        MANAGE + "addons/",
        {"name": "Wax", "price": "40.00", "discount": {"percent": "25", "is_active": True}},
        format="json",
    )
    assert response.status_code == 201
    assert response.json()["final_price"] == "30.00"

    pk = AddOn.objects.get().pk
    removed = staff_client.patch(f"{MANAGE}addons/{pk}/", {"discount": None}, format="json").json()
    assert removed["discount"] is None and removed["final_price"] == "40.00"


def test_all_services_discount(staff_client, half, suv):
    url = MANAGE + "discounts/all-services/"
    assert staff_client.get(url).json() == {"percent": None, "is_active": False}
    assert staff_client.put(url, {"percent": "20", "is_active": True}, format="json").json() == {
        "percent": "20.00", "is_active": True,
    }
    service = staff_client.get(f"{MANAGE}services/{half.pk}/").json()
    assert service["effective_discount_percent"] == "20.00"
    assert staff_client.put(url, {"percent": None}, format="json").json()["percent"] is None


def test_service_image_upload_and_removal(staff_client, half, tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        url = f"{MANAGE}services/{half.pk}/image/"
        response = staff_client.post(url, {"image": png()}, format="multipart")
        assert response.status_code == 200 and response.json()["image"]
        not_an_image = SimpleUploadedFile("a.txt", b"hi")
        assert staff_client.post(url, {"image": not_an_image}, format="multipart").status_code == 400
        removed = staff_client.delete(url)
        assert removed.status_code == 200 and removed.json()["image"] is None
