from django.urls import path
from rest_framework.routers import SimpleRouter

from . import auth
from .views import BookingViewSet, DashboardView

router = SimpleRouter()
router.register("bookings", BookingViewSet, basename="staff-booking")

urlpatterns = [
    path("auth/csrf/", auth.CsrfView.as_view(), name="staff-csrf"),
    path("auth/login/", auth.LoginView.as_view(), name="staff-login"),
    path("auth/logout/", auth.LogoutView.as_view(), name="staff-logout"),
    path("auth/me/", auth.MeView.as_view(), name="staff-me"),
    path("dashboard/", DashboardView.as_view(), name="staff-dashboard"),
    *router.urls,
]
