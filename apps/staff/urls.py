from django.urls import path
from rest_framework.routers import DefaultRouter

from . import auth
from .views import BookingViewSet

router = DefaultRouter()
router.register("bookings", BookingViewSet, basename="staff-booking")

urlpatterns = [
    path("auth/csrf/", auth.CsrfView.as_view()),
    path("auth/login/", auth.LoginView.as_view()),
    path("auth/logout/", auth.LogoutView.as_view()),
    path("auth/me/", auth.MeView.as_view()),
    *router.urls,
]