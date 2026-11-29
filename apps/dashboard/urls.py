from django.contrib.auth.views import LogoutView
from django.urls import path

from . import catalogue_views as cat
from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.HomeView.as_view(), name="home"),
    path("login/", views.StaffLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),

    path("bookings/", views.BookingListView.as_view(), name="booking-list"),
    path("bookings/new/", views.BookingCreateView.as_view(), name="booking-create"),
    path("bookings/<int:pk>/edit/", views.BookingEditView.as_view(), name="booking-edit"),
    path("bookings/<int:pk>/", views.BookingDetailView.as_view(), name="booking-detail"),
    path("bookings/<int:pk>/notes/", views.BookingNotesView.as_view(), name="booking-notes"),
    path("bookings/<int:pk>/confirm/", views.BookingActionView.as_view(), {"action": "confirm"}, name="booking-confirm"),
    path("bookings/<int:pk>/reject/", views.BookingActionView.as_view(), {"action": "reject"}, name="booking-reject"),
    path("bookings/<int:pk>/cancel/", views.BookingActionView.as_view(), {"action": "cancel"}, name="booking-cancel"),

    path("catalogue/services/", cat.ServiceListView.as_view(), name="service-list"),
    path("catalogue/services/new/", cat.ServiceCreateView.as_view(), name="service-create"),
    path("catalogue/services/<int:pk>/", cat.ServiceEditView.as_view(), name="service-edit"),
    path("catalogue/services/<int:pk>/toggle/", cat.ServiceToggleView.as_view(), name="service-toggle"),

    path("catalogue/vehicles/", cat.VehicleListView.as_view(), name="vehicle-list"),
    path("catalogue/vehicles/new/", cat.VehicleCreateView.as_view(), name="vehicle-create"),
    path("catalogue/vehicles/<int:pk>/", cat.VehicleEditView.as_view(), name="vehicle-edit"),
    path("catalogue/vehicles/<int:pk>/toggle/", cat.VehicleToggleView.as_view(), name="vehicle-toggle"),

    path("catalogue/addons/", cat.AddOnListView.as_view(), name="addon-list"),
    path("catalogue/addons/new/", cat.AddOnCreateView.as_view(), name="addon-create"),
    path("catalogue/addons/<int:pk>/", cat.AddOnEditView.as_view(), name="addon-edit"),
    path("catalogue/addons/<int:pk>/toggle/", cat.AddOnToggleView.as_view(), name="addon-toggle"),
]