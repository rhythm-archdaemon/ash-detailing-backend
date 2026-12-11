from django.contrib import admin, messages
from django.db import IntegrityError, transaction
from django.utils import timezone
from .models import Booking

@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = (
        "reference", "date", "slot", "customer_name", "customer_phone",
        "service_type", "vehicle_type", "total_price", "status",
    )
    list_filter = ("status", "date", "slot", "service_type")
    list_select_related = ("service_type", "vehicle_type")
    search_fields = ("reference", "customer_name", "customer_email", "customer_phone")
    date_hierarchy = "date"
    filter_horizontal = ("addons",)
    readonly_fields = ("reference", "service_price", "addons_price", "total_price", "created_at", "updated_at")
    actions = ["confirm_bookings", "reject_bookings"]
    fieldsets = (
        ("Request", {"fields": ("reference", "status", "date", "slot", "service_type", "vehicle_type", "addons")}),
        ("Customer", {"fields": ("customer_name", "customer_email", "customer_phone", "address")}),
        ("Notes", {"fields": ("notes", "admin_notes")}),
        ("Pricing (snapshot)", {"fields": ("service_price", "addons_price", "total_price")}),
        ("Timestamps", {"fields": ("created_at", "updated_at")}),
    )

    def has_add_permission(self, request):
        # Bookings come from the public form; adding here would skip the price snapshot.
        return False

    @admin.action(description="Confirm selected pending bookings")
    def confirm_bookings(self, request, queryset):
        confirmed = skipped = 0
        for booking in queryset.filter(status=Booking.Status.PENDING):
            booking.status = Booking.Status.CONFIRMED
            try:
                with transaction.atomic():
                    booking.save(update_fields=["status", "updated_at"])
            except IntegrityError:  # date already confirmed for another booking
                skipped += 1
            else:
                confirmed += 1
        if confirmed:
            self.message_user(request, f"{confirmed} booking(s) confirmed.", messages.SUCCESS)
        if skipped:
            self.message_user(
                request, f"{skipped} skipped: that date is already confirmed for another booking.", messages.WARNING
            )

    @admin.action(description="Reject selected pending bookings")
    def reject_bookings(self, request, queryset):
        count = queryset.filter(status=Booking.Status.PENDING).update(
            status=Booking.Status.REJECTED, updated_at=timezone.now()
        )
        self.message_user(request, f"{count} booking(s) rejected.", messages.SUCCESS)