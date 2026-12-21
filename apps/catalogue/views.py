from django.db.models import Prefetch, Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import MethodNotAllowed
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.api import (
    AdminViewSet, ImageActionMixin, OptionalSessionMixin, ReadAfterWriteMixin, StaffMixin, read_after_write,
)

from .models import AddOn, Discount, MembershipPlan, Package, ServicePrice, ServiceType, VehicleType
from .pricing import Discounts, package_prices, terms_for_user
from .serializers import (
    AddOnManageSerializer, AddOnPublicSerializer, DiscountInputSerializer, PackageImageSerializer,
    PackagePublicSerializer, PackageReadSerializer, PackageWriteSerializer, PlanPublicSerializer,
    PlanReadSerializer, PlanWriteSerializer, ServiceImageSerializer, ServicePublicSerializer,
    ServiceReadSerializer, ServiceWriteSerializer, VehicleTypeManageSerializer,
    VehicleTypePublicSerializer,
)
from .services import set_discount

# -- Public --------------------------------------------------------------------

CATEGORIES = [
    {
        "key": "DETAILING",
        "label": "Detailing services",
        "description": "Full and speed detailing, packages and add-ons.",
        "endpoints": {
            "services": "/api/catalogue/services/", "packages": "/api/catalogue/packages/",
            "options": "/api/catalogue/options/",
        },
    },
    {
        "key": "MEMBERSHIP",
        "label": "Membership plans",
        "description": "Recurring plans with member prices on every service.",
        "endpoints": {"plans": "/api/catalogue/plans/", "subscribe": "/api/membership/subscribe/"},
    },
    {
        "key": "DIY",
        "label": "Detail your own vehicle",
        "description": "Step-by-step guides by vehicle type, the tools to use, and how to join as field staff.",
        "endpoints": {
            "guides": "/api/diy/guides/", "tools": "/api/tools/", "join_as_staff": "/api/accounts/register/staff/",
        },
    },
]


def pricing_context(request):
    """Serializer context for public views: discounts, the signed-in member's plan terms, vehicles."""
    vehicles = list(VehicleType.objects.filter(is_active=True))
    return {
        "request": request,
        "discounts": Discounts(),
        "terms": terms_for_user(request.user),
        "vehicles": vehicles,
        "vehicle_ids": {v.pk for v in vehicles},
    }


def active_services():
    return ServiceType.objects.filter(is_active=True).prefetch_related(
        "inclusions",
        Prefetch("prices", queryset=ServicePrice.objects.filter(vehicle_type__is_active=True)),
    )


def active_packages():
    return Package.objects.filter(is_active=True).prefetch_related(
        Prefetch("services", queryset=ServiceType.objects.prefetch_related("prices")), "addons"
    )


def _int(value):
    return int(value) if value and value.isdigit() else None


class OptionsView(OptionalSessionMixin, APIView):
    """Everything the booking form needs, in one request. Signed-in members get member prices."""

    throttle_scope = "catalogue_read"

    @extend_schema(responses=dict)
    def get(self, request):
        ctx = pricing_context(request)
        return Response(
            {
                "member_pricing": ctx["terms"] is not None,
                "service_types": ServicePublicSerializer(active_services(), many=True, context=ctx).data,
                "packages": PackagePublicSerializer(active_packages(), many=True, context=ctx).data,
                "vehicle_types": VehicleTypePublicSerializer(ctx["vehicles"], many=True).data,
                "addons": AddOnPublicSerializer(
                    AddOn.objects.filter(is_active=True), many=True, context=ctx
                ).data,
            }
        )


class CategoriesView(OptionalSessionMixin, APIView):
    """The top-level groups for site navigation."""

    throttle_scope = "catalogue_read"

    @extend_schema(responses=dict)
    def get(self, request):
        return Response(CATEGORIES)


class ServiceListView(OptionalSessionMixin, APIView):
    throttle_scope = "catalogue_read"

    @extend_schema(
        parameters=[
            OpenApiParameter("kind", OpenApiTypes.STR, enum=ServiceType.Kind.values),
            OpenApiParameter("vehicle_type", OpenApiTypes.INT, description="Only services offered for it"),
            OpenApiParameter("q", OpenApiTypes.STR),
        ],
        responses=ServicePublicSerializer(many=True),
    )
    def get(self, request):
        params = request.query_params
        qs = active_services()
        if params.get("kind") in ServiceType.Kind.values:
            qs = qs.filter(kind=params["kind"])
        if vehicle_id := _int(params.get("vehicle_type")):
            qs = qs.filter(Q(prices__vehicle_type_id=vehicle_id) | Q(price_on_request=True))
        if q := params.get("q", "").strip():
            qs = qs.filter(Q(name__icontains=q) | Q(summary__icontains=q))
        return Response(ServicePublicSerializer(qs.distinct(), many=True, context=pricing_context(request)).data)


class PackageListView(OptionalSessionMixin, APIView):
    throttle_scope = "catalogue_read"

    @extend_schema(
        parameters=[
            OpenApiParameter("vehicle_type", OpenApiTypes.INT, description="Only packages offered for it"),
            OpenApiParameter("q", OpenApiTypes.STR),
        ],
        responses=PackagePublicSerializer(many=True),
    )
    def get(self, request):
        params = request.query_params
        ctx = pricing_context(request)
        packages = active_packages()
        if q := params.get("q", "").strip():
            packages = packages.filter(Q(name__icontains=q) | Q(summary__icontains=q))
        packages = list(packages)
        if vehicle_id := _int(params.get("vehicle_type")):
            packages = [p for p in packages if package_prices(p, vehicle_id, ctx["discounts"]) is not None]
        return Response(PackagePublicSerializer(packages, many=True, context=ctx).data)


class PlanListView(OptionalSessionMixin, APIView):
    throttle_scope = "catalogue_read"

    @extend_schema(responses=PlanPublicSerializer(many=True))
    def get(self, request):
        ctx = pricing_context(request)
        ctx["services"] = list(active_services())
        plans = MembershipPlan.objects.filter(is_active=True).prefetch_related("perks", "prices")
        return Response(PlanPublicSerializer(plans, many=True, context=ctx).data)


# -- Manage (admins only) --------------------------------------------------------


class RetireOnlyViewSet(AdminViewSet):
    """Items that bookings refer to: no DELETE on the item itself (DELETE is only for /image/)."""

    http_method_names = [*AdminViewSet.http_method_names, "delete"]

    def destroy(self, request, *args, **kwargs):
        raise MethodNotAllowed("DELETE")


class VehicleTypeViewSet(AdminViewSet):
    queryset = VehicleType.objects.all()
    serializer_class = VehicleTypeManageSerializer


class AddOnViewSet(AdminViewSet):
    queryset = AddOn.objects.prefetch_related("discounts")
    serializer_class = AddOnManageSerializer

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        if self.request.method == "GET":
            ctx["discounts"] = Discounts()  # writes build it fresh, after saving
        return ctx


@read_after_write(ServiceWriteSerializer, ServiceReadSerializer)
class ServiceViewSet(ReadAfterWriteMixin, ImageActionMixin, RetireOnlyViewSet):
    read_serializer_class = ServiceReadSerializer

    def get_queryset(self):
        return ServiceType.objects.prefetch_related("inclusions", "prices", "discounts")

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return ServiceWriteSerializer
        if self.action == "image":
            return ServiceImageSerializer
        return ServiceReadSerializer

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        if self.request.method == "GET":
            ctx["discounts"] = Discounts()
        return ctx


@read_after_write(PackageWriteSerializer, PackageReadSerializer)
class PackageViewSet(ReadAfterWriteMixin, ImageActionMixin, RetireOnlyViewSet):
    read_serializer_class = PackageReadSerializer

    def get_queryset(self):
        return Package.objects.prefetch_related(
            Prefetch("services", queryset=ServiceType.objects.prefetch_related("prices")), "addons", "discounts"
        )

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return PackageWriteSerializer
        if self.action == "image":
            return PackageImageSerializer
        return PackageReadSerializer

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["vehicles"] = list(VehicleType.objects.filter(is_active=True))
        if self.request.method == "GET":
            ctx["discounts"] = Discounts()
        return ctx


@read_after_write(PlanWriteSerializer, PlanReadSerializer)
class PlanViewSet(ReadAfterWriteMixin, AdminViewSet):
    read_serializer_class = PlanReadSerializer

    def get_queryset(self):
        return MembershipPlan.objects.prefetch_related("perks", "prices")

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return PlanWriteSerializer
        return PlanReadSerializer


class AllServicesDiscountView(StaffMixin, APIView):
    """One discount for every service and package at once."""

    @staticmethod
    def _current():
        discount = Discount.objects.filter(scope=Discount.Scope.ALL_SERVICES).first()
        return {
            "percent": str(discount.percent) if discount else None,
            "is_active": bool(discount and discount.is_active),
        }

    @extend_schema(responses=DiscountInputSerializer)
    def get(self, request):
        return Response(self._current())

    @extend_schema(request=DiscountInputSerializer, responses=DiscountInputSerializer)
    def put(self, request):
        """{"percent": 10, "is_active": true} sets it. {"percent": null} removes it."""
        serializer = DiscountInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        set_discount(None, serializer.validated_data["percent"], serializer.validated_data["is_active"])
        return Response(self._current())