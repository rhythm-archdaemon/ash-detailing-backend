from django.contrib.admin.sites import site
from django.core.management import call_command

from apps.bookings.models import Booking
from apps.bookings.services import create_booking
from apps.catalogue.models import ServiceType


def test_openapi_schema_builds(public_client):
    response = public_client.get("/api/schema/")
    assert response.status_code == 200
    assert "/api/staff/bookings/" in response.content.decode()


def test_seed_command_builds_and_clears_demo_data(db):
    call_command("seed_bookings", count=30, days=20, seed=1, force=True)
    assert Booking.objects.count() == 30 and ServiceType.objects.exists()
    call_command("seed_bookings", clear=True, force=True)
    assert Booking.objects.count() == 0


def test_admin_confirm_action_uses_the_shared_rules(rf, staff, half, suv):
    from django.contrib.messages.storage.fallback import FallbackStorage

    from apps.bookings.admin import BookingAdmin

    booking = create_booking(
        service_type=half, vehicle_type=suv, date="2030-01-01", slot="MORNING",
        customer_name="S", customer_phone="+61 400 000 000", address="a",
    )
    request = rf.post("/")
    request.user = staff
    request.session = {}
    request._messages = FallbackStorage(request)
    admin = BookingAdmin(Booking, site)
    admin.confirm_bookings(request, Booking.objects.all())
    booking.refresh_from_db()
    assert booking.status == "CONFIRMED"
