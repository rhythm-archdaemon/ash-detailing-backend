from rest_framework import serializers

from apps.bookings.models import BookedSlot, Booking
from apps.bookings.services import BookingError, create_booking, update_booking
from apps.bookings.slots import SLOT_CHOICES
from apps.catalogue.models import AddOn, ServiceType, VehicleType


class NameSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class BookingListSerializer(serializers.ModelSerializer):
    service_type = serializers.StringRelatedField()
    vehicle_type = serializers.StringRelatedField()

    class Meta:
        model = Booking
        fields = (
            "id", "reference", "status", "date", "slot", "customer_name", "customer_phone",
            "service_type", "vehicle_type", "total_price", "created_at",
        )


class BookingDetailSerializer(serializers.ModelSerializer):
    service_type = NameSerializer(read_only=True)
    vehicle_type = NameSerializer(read_only=True)
    addons = NameSerializer(many=True, read_only=True)
    slot_conflict = serializers.SerializerMethodField(
        help_text="True when a pending request can't be confirmed because its slot is taken."
    )
    same_date = serializers.SerializerMethodField(
        help_text="Other pending or confirmed bookings on the same date."
    )

    class Meta:
        model = Booking
        fields = (
            "id", "reference", "status", "date", "slot",
            "customer_name", "customer_email", "customer_phone", "address",
            "service_type", "vehicle_type", "addons", "notes", "admin_notes",
            "service_price", "addons_price", "discount_amount", "total_price",
            "slot_conflict", "same_date", "created_at", "updated_at",
        )

    def get_slot_conflict(self, obj) -> bool:
        if obj.status != Booking.Status.PENDING:
            return False
        return BookedSlot.conflicts(obj.date, obj.slot, exclude_booking_id=obj.pk)

    def get_same_date(self, obj) -> list[dict]:
        others = (
            Booking.objects.filter(
                date=obj.date, status__in=[Booking.Status.PENDING, Booking.Status.CONFIRMED]
            )
            .exclude(pk=obj.pk)
            .order_by("slot", "created_at")
        )
        return [
            {"id": b.pk, "reference": b.reference, "customer_name": b.customer_name,
             "slot": b.slot, "status": b.status}
            for b in others
        ]


class BookingWriteSerializer(serializers.ModelSerializer):
    """Staff create / edit, for bookings taken by phone or in person.

    Pricing, slot rules and availability live in apps.bookings.services."""

    status = serializers.ChoiceField(
        choices=[(Booking.Status.PENDING, "Pending"), (Booking.Status.CONFIRMED, "Confirmed")],
        required=False,
        help_text="Create only. Defaults to CONFIRMED. Use the confirm/reject/cancel actions after that.",
    )
    slot = serializers.ChoiceField(
        choices=SLOT_CHOICES, required=False,
        help_text="MORNING or AFTERNOON. Not needed for full-day services.",
    )
    service_type = serializers.PrimaryKeyRelatedField(queryset=ServiceType.objects.all())
    vehicle_type = serializers.PrimaryKeyRelatedField(queryset=VehicleType.objects.all())
    addons = serializers.PrimaryKeyRelatedField(
        queryset=AddOn.objects.all(), many=True, required=False
    )
    customer_email = serializers.EmailField(required=False, allow_blank=True)
    total_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=0, required=False,
        help_text="The agreed total. Leave out to follow the catalogue price.",
    )

    class Meta:
        model = Booking
        fields = (
            "status", "date", "slot", "service_type", "vehicle_type", "addons",
            "customer_name", "customer_email", "customer_phone", "address",
            "notes", "admin_notes", "total_price",
        )

    @staticmethod
    def _check_usable(item, current_ids, label):
        # Only active items can be newly chosen; a booking may keep one that was retired since.
        if not item.is_active and item.pk not in current_ids:
            raise serializers.ValidationError({label: f"“{item}” is no longer offered."})

    def validate(self, attrs):
        booking = self.instance
        if booking and "status" in attrs:
            raise serializers.ValidationError(
                {"status": "Use the confirm, reject or cancel actions to change the status."}
            )
        if "service_type" in attrs:
            self._check_usable(
                attrs["service_type"], {booking.service_type_id} if booking else set(), "service_type"
            )
        if "vehicle_type" in attrs:
            self._check_usable(
                attrs["vehicle_type"], {booking.vehicle_type_id} if booking else set(), "vehicle_type"
            )
        if "addons" in attrs:
            current = set(booking.addons.values_list("pk", flat=True)) if booking else set()
            for addon in attrs["addons"]:
                self._check_usable(addon, current, "addons")
        return attrs

    def create(self, validated_data):
        status = validated_data.pop("status", Booking.Status.CONFIRMED)
        addons = validated_data.pop("addons", [])
        try:
            return create_booking(status=status, addons=addons, **validated_data)
        except BookingError as exc:
            raise serializers.ValidationError({exc.field or "detail": exc.message}) from exc

    def update(self, instance, validated_data):
        addons = validated_data.pop("addons", None)
        total_price = validated_data.pop("total_price", None)
        try:
            return update_booking(instance, validated_data, addons=addons, total_price=total_price)
        except BookingError as exc:
            raise serializers.ValidationError({exc.field or "detail": exc.message}) from exc


class NotesSerializer(serializers.Serializer):
    admin_notes = serializers.CharField(allow_blank=True, max_length=5000)
