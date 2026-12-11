from django.db.models import Q
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.bookings.models import Booking
from apps.bookings.services import BookingError, transition_booking

from .base import StaffMixin, StaffPagination
from .serializers import BookingDetailSerializer, BookingListSerializer, NotesSerializer


class BookingViewSet(StaffMixin, viewsets.ReadOnlyModelViewSet):
    pagination_class = StaffPagination

    def get_queryset(self):
        qs = Booking.objects.select_related("service_type", "vehicle_type").prefetch_related("addons")
        params = self.request.query_params
        if params.get("status") in Booking.Status.values:
            qs = qs.filter(status=params["status"])
        q = params.get("q", "").strip()
        if q:
            qs = qs.filter(
                Q(reference__icontains=q) | Q(customer_name__icontains=q)
                | Q(customer_email__icontains=q) | Q(customer_phone__icontains=q)
            )
        return qs

    def get_serializer_class(self):
        return BookingListSerializer if self.action == "list" else BookingDetailSerializer

    def _transition(self, name):
        booking = self.get_object()
        try:
            booking = transition_booking(booking.pk, name)
        except BookingError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=409)
        return Response(BookingDetailSerializer(booking).data)

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        return self._transition("confirm")

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._transition("reject")

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._transition("cancel")

    @action(detail=True, methods=["patch"])
    def notes(self, request, pk=None):
        booking = self.get_object()
        serializer = NotesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        booking.admin_notes = serializer.validated_data["admin_notes"]
        booking.save(update_fields=["admin_notes", "updated_at"])
        return Response(BookingDetailSerializer(booking).data)