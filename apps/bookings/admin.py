from django.contrib import admin, messages

from .models import Booking
from .services import BookingError, transition_booking


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = (
        "reference", "date", "slot", "customer_name", "customer_phone",
        "item_name", "vehicle_type", "total_price", "status",
    )
    list_filter = ("status", "date", "slot")
    list_select_related = ("service_type", "package", "vehicle_type")
    # In fieldsets, "Request": replace "service_type" with "service_type", "package" and add "member", "plan".
    # In readonly_fields, add "plan"
    search_fields = ("reference", "customer_name", "customer_email", "customer_phone")
    date_hierarchy = "date"
    filter_horizontal = ("addons",)
    readonly_fields = (
        "reference", "status", "service_price", "addons_price", "discount_amount", "total_price",
        "created_at", "updated_at",
    )
    actions = ["confirm_bookings", "reject_bookings"]
    fieldsets = (
        ("Request", {"fields": ("reference", "status", "date", "slot", "service_type", "vehicle_type", "addons")}),
        ("Customer", {"fields": ("customer_name", "customer_email", "customer_phone", "address")}),
        ("Notes", {"fields": ("notes", "admin_notes")}),
        ("Pricing (snapshot)", {"fields": ("service_price", "addons_price", "discount_amount", "total_price")}),
        ("Timestamps", {"fields": ("created_at", "updated_at")}),
    )

    def has_add_permission(self, request):
        # New bookings come from the public form or the staff API, which take the price snapshot.
        return False

    def _run(self, request, queryset, action, past):
        done, problems = 0, []
        for booking in queryset.filter(status=Booking.Status.PENDING):
            try:
                transition_booking(booking.pk, action)
            except BookingError as exc:
                problems.append(f"{booking.reference}: {exc.message}")
            else:
                done += 1
        if done:
            self.message_user(request, f"{done} booking(s) {past}.", messages.SUCCESS)
        for problem in problems:
            self.message_user(request, problem, messages.WARNING)

    @admin.action(description="Confirm selected pending bookings")
    def confirm_bookings(self, request, queryset):
        self._run(request, queryset, "confirm", "confirmed")

    @admin.action(description="Reject selected pending bookings")
    def reject_bookings(self, request, queryset):
        self._run(request, queryset, "reject", "rejected")
