from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.api import MemberMixin, StaffMixin, StaffPagination

from .models import Membership
from .serializers import MembershipAdminSerializer, MembershipSerializer, SubscribeSerializer
from .services import (
    MembershipError, activate_membership, cancel_membership, renew_membership, request_membership,
)


def _error(exc):
    return Response({"detail": exc.message, "code": exc.code}, status=409)


class MyMembershipView(MemberMixin, APIView):
    throttle_scope = "membership_write"

    @extend_schema(responses=MembershipSerializer(allow_null=True))
    def get(self, request):
        membership = getattr(request.user, "membership", None)
        return Response(MembershipSerializer(membership).data if membership else None)


class SubscribeView(MemberMixin, APIView):
    throttle_scope = "membership_write"

    @extend_schema(request=SubscribeSerializer, responses={201: MembershipSerializer})
    def post(self, request):
        serializer = SubscribeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            membership = request_membership(request.user, serializer.validated_data["plan"])
        except MembershipError as exc:
            return _error(exc)
        return Response(MembershipSerializer(membership).data, status=201)


class CancelView(MemberMixin, APIView):
    throttle_scope = "membership_write"

    @extend_schema(request=None, responses=MembershipSerializer)
    def post(self, request):
        membership = getattr(request.user, "membership", None)
        if membership is None:
            return Response({"detail": "You have no membership.", "code": "none"}, status=409)
        try:
            membership = cancel_membership(membership)
        except MembershipError as exc:
            return _error(exc)
        return Response(MembershipSerializer(membership).data)


class MembershipAdminViewSet(StaffMixin, viewsets.ReadOnlyModelViewSet):
    """Admin view of every membership, with the payment-driven actions."""

    serializer_class = MembershipAdminSerializer
    pagination_class = StaffPagination

    def get_queryset(self):
        qs = Membership.objects.select_related("user", "plan").order_by("-requested_at")
        params = self.request.query_params
        if params.get("status") in Membership.Status.values:
            qs = qs.filter(status=params["status"])
        if q := params.get("q", "").strip():
            qs = qs.filter(
                Q(user__email__icontains=q) | Q(user__first_name__icontains=q) | Q(user__last_name__icontains=q)
            )
        return qs

    def _run(self, fn):
        membership = self.get_object()
        try:
            fn(membership)
        except MembershipError as exc:
            return _error(exc)
        return Response(self.get_serializer(self.get_queryset().get(pk=membership.pk)).data)

    @extend_schema(request=None, responses=MembershipAdminSerializer)
    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        return self._run(activate_membership)

    @extend_schema(request=None, responses=MembershipAdminSerializer)
    @action(detail=True, methods=["post"])
    def renew(self, request, pk=None):
        return self._run(renew_membership)

    @extend_schema(request=None, responses=MembershipAdminSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._run(cancel_membership)