from datetime import date, datetime, timedelta

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalogue.models import Package, ServiceType
from apps.users.api import OptionalSessionMixin, PublicMixin

from .serializers import BookingCreateSerializer
from .services import slot_choices, taken_by_date, taken_slots
from .slots import SINGLE_SLOTS


class AvailabilityView(PublicMixin, APIView):
    """
    GET ?month=YYYY-MM -> {"month": ..., "taken": {"2026-12-05": ["MORNING"], ...}}
    GET ?date=YYYY-MM-DD[&service=ID | &package=ID] ->
        {"date": ..., "slots": {"MORNING": true, ...}, "full_day": false, "choices": ["AFTERNOON"]}
    `choices` is what the customer can pick for that service or package. Only CONFIRMED bookings hold
    slots; PENDING ones are ignored. Dates missing from "taken" are free.
    """

    throttle_scope = "booking_read"

    @extend_schema(
        parameters=[
            OpenApiParameter("month", OpenApiTypes.STR, description="YYYY-MM"),
            OpenApiParameter("date", OpenApiTypes.DATE, description="YYYY-MM-DD"),
            OpenApiParameter("service", OpenApiTypes.INT, description="With date: tailor `choices` to this service"),
            OpenApiParameter("package", OpenApiTypes.INT, description="With date: tailor `choices` to this package"),
        ],
        responses=dict,
    )
    def get(self, request):
        params = request.query_params
        date_param, month_param = params.get("date"), params.get("month")

        if date_param:
            try:
                day = date.fromisoformat(date_param)
            except ValueError:
                return Response({"detail": "Use the format YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
            item = None
            if params.get("service", "").isdigit():
                item = ServiceType.objects.filter(pk=params["service"], is_active=True).first()
            elif params.get("package", "").isdigit():
                item = Package.objects.filter(pk=params["package"], is_active=True).first()
            taken = taken_slots(day)
            return Response(
                {
                    "date": day.isoformat(),
                    "slots": {slot: slot not in taken for slot in SINGLE_SLOTS},
                    "full_day": not taken,
                    "choices": slot_choices(item, day),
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


class BookingCreateView(OptionalSessionMixin, generics.CreateAPIView):
    """Create-only. There is deliberately no list or detail endpoint (it would expose customer data).

    Guests can book freely; a signed-in member is recognised and priced on their plan."""

    serializer_class = BookingCreateSerializer
    throttle_scope = "booking_create"