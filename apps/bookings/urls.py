from django.urls import path

from apps.catalogue.views import OptionsView

from .views import AvailabilityView, BookingCreateView

urlpatterns = [
    path("", BookingCreateView.as_view(), name="booking-create"),
    # Same view as /api/catalogue/options/, kept so existing frontend calls keep working.
    path("options/", OptionsView.as_view(), name="booking-options"),
    path("availability/", AvailabilityView.as_view(), name="booking-availability"),
]
