from rest_framework.authentication import SessionAuthentication
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAdminUser


class StaffMixin:
    """Every staff view: session login (CSRF enforced) and is_staff required."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAdminUser]


class StaffPagination(PageNumberPagination):
    page_size = 20