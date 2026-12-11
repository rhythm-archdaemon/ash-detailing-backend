from datetime import date, datetime, timedelta

from django.db.models import Prefetch
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .models import SINGLE_SLOTS
from apps.catalogue.models import AddOn, ServicePrice, ServiceType, VehicleType
from apps.catalogue.pricing import Discounts
from apps.catalogue.serializers import (
    AddOnPublicSerializer,
    ServicePublicSerializer,
    VehicleTypePublicSerializer,
)
from .serializers import BookingCreateSerializer
from .services import taken_by_date, taken_slots


class PublicView:
    """Public, anonymous endpoints: no session auth (so no CSRF), but rate-limited."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]


class OptionsView(PublicView, APIView):
    """Everything the booking form needs, in one request."""

    throttle_scope = "booking_read"

    def get(self, request):
        services = ServiceType.objects.filter(is_active=True).prefetch_related(
            "inclusions",
            Prefetch("prices", queryset=ServicePrice.objects.filter(vehicle_type__is_active=True)),
        )
        ctx = {"discounts": Discounts()}
        return Response(
            {
                "service_types": ServiceTypeSerializer(services, many=True, context=ctx).data,
                "vehicle_types": VehicleTypeSerializer(VehicleType.objects.filter(is_active=True), many=True).data,
                "addons": AddOnSerializer(AddOn.objects.filter(is_active=True), many=True, context=ctx).data,
            }
        )


class AvailabilityView(PublicView, APIView):
    """
    GET ?month=YYYY-MM -> {"month": ..., "taken": {"2026-12-05": ["MORNING"], ...}}
    GET ?date=YYYY-MM-DD -> {"date": ..., "slots": {"MORNING": true, "AFTERNOON": false}, "full_day": false}
    Only CONFIRMED bookings hold slots; PENDING ones are ignored. Dates missing from "taken" are fully free.
    """

    throttle_scope = "booking_read"

    def get(self, request):
        date_param = request.query_params.get("date")
        month_param = request.query_params.get("month")

        if date_param:
            try:
                day = date.fromisoformat(date_param)
            except ValueError:
                return Response({"detail": "Use the format YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
            taken = taken_slots(day)
            return Response(
                {
                    "date": day.isoformat(),
                    "slots": {slot: slot not in taken for slot in SINGLE_SLOTS},
                    "full_day": not taken,
                }
            )

        if month_param:
            try:
                start = datetime.strptime(month_param, "%Y-%m").date()
            except ValueError:
                return Response({"detail": "Use the format YYYY-MM."}, status=status.HTTP_400_BAD_REQUEST)
            end = (start + timedelta(days=32)).replace(day=1)
            return Response({"month": month_param, "taken": taken_by_date(start, end)})

        return Response(
            {"detail": "Provide ?date=YYYY-MM-DD or ?month=YYYY-MM."}, status=status.HTTP_400_BAD_REQUEST
        )


class BookingCreateView(PublicView, generics.CreateAPIView):
    """Create-only. There is deliberately no list or detail endpoint (it would expose customer data)."""

    serializer_class = BookingCreateSerializer
    throttle_scope = "booking_create"