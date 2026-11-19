from django.urls import path

from .views import AvailabilityView, BookingCreateView, OptionsView

urlpatterns = [
    path("", BookingCreateView.as_view(), name="booking-create"),
    path("options/", OptionsView.as_view(), name="booking-options"),
    path("availability/", AvailabilityView.as_view(), name="booking-availability"),
]