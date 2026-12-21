from django.urls import path

from . import accounts
from .api import CsrfView

urlpatterns = [
    path("csrf/", CsrfView.as_view(), name="account-csrf"),
    path("register/member/", accounts.RegisterMemberView.as_view(), name="account-register-member"),
    path("register/staff/", accounts.RegisterFieldStaffView.as_view(), name="account-register-staff"),
    path("login/", accounts.LoginView.as_view(), name="account-login"),
    path("logout/", accounts.LogoutView.as_view(), name="account-logout"),
    path("me/", accounts.MeView.as_view(), name="account-me"),
]