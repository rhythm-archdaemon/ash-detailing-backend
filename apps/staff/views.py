from datetime import date

from django.db.models import Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status as http
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.bookings.models import Booking
from apps.bookings.services import BookingError, transition_booking
from apps.users.api import StaffMixin, StaffPagination

from .serializers import (
    BookingDetailSerializer,
    BookingListSerializer,
    BookingWriteSerializer,
    NotesSerializer,
)
from .stats import CHART_RANGES, dashboard_summary

ORDERINGS = {"date", "-date", "created_at", "-created_at"}
# Rules a staff member can run into, as opposed to input mistakes.
CONFLICT_CODES = {"slot_taken", "wrong_status"}


def _parse_date(value):
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


class BookingViewSet(StaffMixin, viewsets.ModelViewSet):
    """Staff bookings: list, detail, create, edit, and the confirm / reject / cancel actions."""

    http_method_names = ["get", "post", "put", "patch", "head", "options"]  # no DELETE
    pagination_class = StaffPagination

    def get_queryset(self):
        qs = Booking.objects.select_related("service_type", "vehicle_type").prefetch_related("addons")
        params = self.request.query_params
        if params.get("status") in Booking.Status.values:
            qs = qs.filter(status=params["status"])
        if date_from := _parse_date(params.get("date_from")):
            qs = qs.filter(date__gte=date_from)
        if date_to := _parse_date(params.get("date_to")):
            qs = qs.filter(date__lte=date_to)
        if q := params.get("q", "").strip():
            qs = qs.filter(
                Q(reference__icontains=q) | Q(customer_name__icontains=q)
                | Q(customer_email__icontains=q) | Q(customer_phone__icontains=q)
            )
        if params.get("ordering") in ORDERINGS:
            qs = qs.order_by(params["ordering"], "-created_at")
        return qs

    def get_serializer_class(self):
        if self.action == "list":
            return BookingListSerializer
        if self.action in ("create", "update", "partial_update"):
            return BookingWriteSerializer
        if self.action == "notes":
            return NotesSerializer
        return BookingDetailSerializer

    def _detail(self, pk, response_status=http.HTTP_200_OK):
        booking = self.get_queryset().get(pk=pk)  # fresh, so related rows reflect the save
        return Response(BookingDetailSerializer(booking).data, status=response_status)

    @extend_schema(
        parameters=[
            OpenApiParameter("status", OpenApiTypes.STR, enum=Booking.Status.values),
            OpenApiParameter("q", OpenApiTypes.STR, description="Reference, name, email or phone"),
            OpenApiParameter("date_from", OpenApiTypes.DATE),
            OpenApiParameter("date_to", OpenApiTypes.DATE),
            OpenApiParameter("ordering", OpenApiTypes.STR, enum=sorted(ORDERINGS)),
        ]
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @extend_schema(responses=BookingDetailSerializer)
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        booking = serializer.save()
        return self._detail(booking.pk, http.HTTP_201_CREATED)

    @extend_schema(responses=BookingDetailSerializer)
    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        booking = self.get_object()
        serializer = self.get_serializer(booking, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return self._detail(booking.pk)

    def _transition(self, name):
        booking = self.get_object()
        try:
            transition_booking(booking.pk, name)
        except BookingError as exc:
            code = http.HTTP_409_CONFLICT if exc.code in CONFLICT_CODES else http.HTTP_400_BAD_REQUEST
            return Response({"detail": exc.message, "code": exc.code}, status=code)
        return self._detail(booking.pk)

    @extend_schema(request=None, responses=BookingDetailSerializer)
    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        return self._transition("confirm")

    @extend_schema(request=None, responses=BookingDetailSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._transition("reject")

    @extend_schema(request=None, responses=BookingDetailSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._transition("cancel")

    @extend_schema(request=NotesSerializer, responses=BookingDetailSerializer)
    @action(detail=True, methods=["patch"])
    def notes(self, request, pk=None):
        booking = self.get_object()
        serializer = NotesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        booking.admin_notes = serializer.validated_data["admin_notes"]
        booking.save(update_fields=["admin_notes", "updated_at"])
        return self._detail(booking.pk)


class DashboardView(StaffMixin, APIView):
    """Headline numbers and the requests-per-day chart.

    For the lists under them, use /bookings/?status=PENDING and
    /bookings/?status=CONFIRMED&date_from=<today>&ordering=date."""

    @extend_schema(
        parameters=[OpenApiParameter("range", OpenApiTypes.INT, enum=list(CHART_RANGES))],
        responses=dict,
    )
    def get(self, request):
        try:
            days = int(request.query_params.get("range", 30))
        except ValueError:
            days = 30
        if days not in CHART_RANGES:
            days = 30
        return Response(dashboard_summary(days))
