"""Create fake bookings so the staff dashboard and chart have something to show.

    uv run python manage.py seed_bookings
    uv run python manage.py seed_bookings --count 300 --days 30 --seed 42
    uv run python manage.py seed_bookings --clear
"""
import random
from collections import Counter
from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.bookings.models import Booking
from apps.bookings.slots import FULL_DAY, SINGLE_SLOTS
from apps.catalogue.models import (
    AddOn,
    ServiceInclusion,
    ServicePrice,
    ServiceType,
    VehicleType,
)
from apps.catalogue.pricing import quote

# Reserved fictional phone range. It is also how --clear recognises demo bookings.
DEMO_PHONE_PREFIX = "+1 555 01"

FIRST = ["Sam", "Priya", "Alex", "Anita", "Rohan", "Maya", "Jordan", "Kiran", "Elena", "Omar"]
LAST = ["Sharma", "Rai", "Lopez", "Karki", "Nguyen", "Adams", "Thapa", "Silva", "Khan", "Murphy"]
STREETS = ["Maple Street", "Station Road", "Park Avenue", "Hill Road", "Lake View", "Garden Lane"]
NOTES = [
    "", "", "", "Park on the left side of the gate.", "Please call before arriving.",
    "Dog in the yard.", "Gate code is 4821.", "Car is very muddy inside.",
]
STATUSES = ["PENDING", "CONFIRMED", "REJECTED", "CANCELLED"]


class Command(BaseCommand):
    help = "Create fake bookings for testing the staff dashboard."

    def add_arguments(self, parser):
        parser.add_argument("--count", type=int, default=120, help="How many bookings to create.")
        parser.add_argument("--days", type=int, default=90, help="Spread requests over this many past days.")
        parser.add_argument("--seed", type=int, default=None, help="Fixed seed, for the same data every run.")
        parser.add_argument("--clear", action="store_true", help="Delete the demo bookings and exit.")
        parser.add_argument("--force", action="store_true", help="Allow running while DEBUG is off.")

    def handle(self, *args, **opts):
        if not settings.DEBUG and not opts["force"]:
            raise CommandError("Refusing to create fake bookings while DEBUG is off. Use --force.")

        demo = Booking.objects.filter(customer_phone__startswith=DEMO_PHONE_PREFIX)
        if opts["clear"]:
            count = demo.count()
            demo.delete()
            self.stdout.write(self.style.SUCCESS(f"Removed {count} demo booking(s)."))
            return

        rng = random.Random(opts["seed"])
        self.ensure_catalogue()

        services = list(ServiceType.objects.filter(is_active=True))
        vehicles = list(VehicleType.objects.filter(is_active=True))
        addons = list(AddOn.objects.filter(is_active=True))
        priced = set(ServicePrice.objects.values_list("service_type_id", "vehicle_type_id"))
        combos = [
            (s, v) for s in services for v in vehicles if s.price_on_request or (s.pk, v.pk) in priced
        ]
        if not combos:
            raise CommandError("No bookable service and vehicle combinations. Add services with prices first.")

        today = timezone.localdate()
        days, count = max(opts["days"], 1), opts["count"]

        # More requests on weekends and a gentle upward trend, so the chart has a shape.
        weights = []
        for age in range(days):
            day = today - timedelta(days=age)
            trend = 1 + 1.5 * (1 - age / days)
            weekend = 1.4 if day.weekday() >= 5 else 1.0
            weights.append(trend * weekend * rng.uniform(0.4, 1.6))
        ages = rng.choices(range(days), weights=weights, k=count)

        created = Counter()
        for age in ages:
            created_day = today - timedelta(days=age)
            created_at = timezone.make_aware(
                datetime.combine(created_day, time(rng.randint(8, 21), rng.randint(0, 59)))
            )
            service, vehicle = rng.choice(combos)
            chosen = rng.sample(addons, min(len(addons), rng.choices([0, 1, 2, 3], [4, 3, 2, 1])[0]))
            q = quote(service, vehicle, chosen)
            first, last = rng.choice(FIRST), rng.choice(LAST)

            booking = Booking.objects.create(
                date=created_day + timedelta(days=rng.randint(1, 14)),
                slot=FULL_DAY if service.is_full_day else rng.choice(SINGLE_SLOTS),
                customer_name=f"{first} {last}",
                customer_email=rng.choice([f"{first}.{last}{rng.randint(1, 99)}@example.com".lower(), ""]),
                customer_phone=f"{DEMO_PHONE_PREFIX}{rng.randint(0, 99):02d}",
                address=f"{rng.randint(1, 120)} {rng.choice(STREETS)}",
                service_type=service,
                vehicle_type=vehicle,
                notes=rng.choice(NOTES),
                service_price=q.service_price,
                addons_price=q.addons_price,
                discount_amount=q.discount_amount,
                total_price=q.total,
            )
            booking.addons.set(chosen)

            # Recent requests are mostly still pending; older ones have mostly been decided.
            status = rng.choices(STATUSES, (50, 35, 8, 7) if age <= 3 else (4, 66, 18, 12))[0]
            if status != "PENDING":
                try:
                    with transaction.atomic():
                        booking.status = status
                        booking.save(update_fields=["status", "updated_at"])
                except IntegrityError:
                    status = "PENDING"  # that slot is already held by another demo booking
            created[status] += 1

            # created_at is auto-set, so backdate it afterwards (update() skips save()).
            Booking.objects.filter(pk=booking.pk).update(created_at=created_at, updated_at=created_at)

        summary = ", ".join(f"{name.lower()}: {n}" for name, n in sorted(created.items()))
        self.stdout.write(self.style.SUCCESS(f"Created {count} demo bookings over {days} days ({summary})."))
        self.stdout.write("Remove them with: python manage.py seed_bookings --clear")

    def ensure_catalogue(self):
        """Only if the catalogue is empty, create a small demo one."""
        if ServiceType.objects.exists() and VehicleType.objects.exists():
            return
        vehicles = [
            VehicleType.objects.get_or_create(name=n, defaults={"display_order": i})[0]
            for i, n in enumerate(["Car", "SUV", "Truck", "Van"])
        ]
        services = [
            ("Interior Detail", "SPEED", 80, ["Full vacuum", "Dashboard and console wipe-down", "Seats and mats cleaned"]),
            ("Exterior Detail", "SPEED", 90, ["Hand wash", "Wheel and tyre clean", "Spray wax"]),
            ("Full Detailing", "FULL", 160, ["Everything in Interior and Exterior", "Paint sealant", "Window polish"]),
        ]
        for i, (name, kind, base, bullets) in enumerate(services):
            service, _ = ServiceType.objects.get_or_create(
                name=name, defaults={"kind": kind, "display_order": i}
            )
            for j, text in enumerate(bullets):
                ServiceInclusion.objects.get_or_create(
                    service_type=service, text=text, defaults={"display_order": j}
                )
            for k, vehicle in enumerate(vehicles):
                ServicePrice.objects.get_or_create(
                    service_type=service, vehicle_type=vehicle, defaults={"price": base + 20 * k}
                )
        ServiceType.objects.get_or_create(
            name="Not sure", defaults={"price_on_request": True, "display_order": 9}
        )
        for i, (name, price) in enumerate(
            [("Pet hair removal", 15), ("Deep shampoo and steam", 30),
             ("Engine bay clean", 25), ("Clay bar treatment", 35)]
        ):
            AddOn.objects.get_or_create(name=name, defaults={"price": price, "display_order": i})
        self.stdout.write("No catalogue found: created a small demo one (not removed by --clear).")
