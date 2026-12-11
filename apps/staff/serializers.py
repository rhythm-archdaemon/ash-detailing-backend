from rest_framework import serializers

from apps.bookings.models import Booking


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

    class Meta:
        model = Booking
        fields = (
            "id", "reference", "status", "date", "slot",
            "customer_name", "customer_email", "customer_phone", "address",
            "service_type", "vehicle_type", "addons", "notes", "admin_notes",
            "service_price", "addons_price", "discount_amount", "total_price",
            "created_at", "updated_at",
        )
        read_only_fields = fields


class NotesSerializer(serializers.Serializer):
    admin_notes = serializers.CharField(allow_blank=True, max_length=5000)