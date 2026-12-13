from datetime import date, datetime, timedelta

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.api import PublicMixin

from .serializers import BookingCreateSerializer
from .services import taken_by_date, taken_slots
from .slots import SINGLE_SLOTS


class AvailabilityView(PublicMixin, APIView):
    """
    GET ?month=YYYY-MM -> {"month": ..., "taken": {"2026-12-05": ["MORNING"], ...}}
    GET ?date=YYYY-MM-DD -> {"date": ..., "slots": {"MORNING": true, "AFTERNOON": false}, "full_day": false}
    Only CONFIRMED bookings hold slots; PENDING ones are ignored. Dates missing from "taken" are free.
    """

    throttle_scope = "booking_read"

    @extend_schema(
        parameters=[
            OpenApiParameter("month", OpenApiTypes.STR, description="YYYY-MM"),
            OpenApiParameter("date", OpenApiTypes.DATE, description="YYYY-MM-DD"),
        ],
        responses=dict,
    )
    def get(self, request):
        date_param = request.query_params.get("date")
        month_param = request.query_params.get("month")

        if date_param:
            try:
                day = date.fromisoformat(date_param)
            except ValueError:
                return Response(
                    {"detail": "Use the format YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST
                )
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
                return Response(
                    {"detail": "Use the format YYYY-MM."}, status=status.HTTP_400_BAD_REQUEST
                )
            end = (start + timedelta(days=32)).replace(day=1)
            return Response({"month": month_param, "taken": taken_by_date(start, end)})

        return Response(
            {"detail": "Provide ?date=YYYY-MM-DD or ?month=YYYY-MM."},
            status=status.HTTP_400_BAD_REQUEST,
        )


class BookingCreateView(PublicMixin, generics.CreateAPIView):
    """Create-only. There is deliberately no list or detail endpoint (it would expose customer data)."""

    serializer_class = BookingCreateSerializer
    throttle_scope = "booking_create"
