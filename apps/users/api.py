"""Base classes shared by every API view in the project."""
from rest_framework.authentication import SessionAuthentication
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.throttling import ScopedRateThrottle


class StaffMixin:
    """Staff-only views: session login (CSRF enforced) and is_staff required."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAdminUser]


class StaffPagination(PageNumberPagination):
    page_size = 20


class PublicMixin:
    """Anonymous, rate-limited views (no session, so no CSRF). Set throttle_scope on the view."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
