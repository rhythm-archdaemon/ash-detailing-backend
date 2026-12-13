from django.db.models import Prefetch
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import MethodNotAllowed
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.api import PublicMixin, StaffMixin

from .models import AddOn, Discount, ServicePrice, ServiceType, VehicleType
from .pricing import Discounts
from .serializers import (
    AddOnManageSerializer,
    AddOnPublicSerializer,
    DiscountInputSerializer,
    ServiceImageSerializer,
    ServicePublicSerializer,
    ServiceReadSerializer,
    ServiceWriteSerializer,
    VehicleTypeManageSerializer,
    VehicleTypePublicSerializer,
)
from .services import set_discount

# -- Public --------------------------------------------------------------------


class OptionsView(PublicMixin, APIView):
    """Everything the booking form needs, in one request."""

    throttle_scope = "catalogue_read"

    @extend_schema(responses=dict)
    def get(self, request):
        services = ServiceType.objects.filter(is_active=True).prefetch_related(
            "inclusions",
            Prefetch("prices", queryset=ServicePrice.objects.filter(vehicle_type__is_active=True)),
        )
        ctx = {"request": request, "discounts": Discounts()}
        return Response(
            {
                "service_types": ServicePublicSerializer(services, many=True, context=ctx).data,
                "vehicle_types": VehicleTypePublicSerializer(
                    VehicleType.objects.filter(is_active=True), many=True
                ).data,
                "addons": AddOnPublicSerializer(
                    AddOn.objects.filter(is_active=True), many=True, context=ctx
                ).data,
            }
        )


# -- Manage (staff only) -------------------------------------------------------


class ManageViewSet(StaffMixin, viewsets.ModelViewSet):
    # No DELETE: past bookings refer to these rows, so retire an item with PATCH {"is_active": false}.
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    pagination_class = None  # these lists are small, so return plain arrays

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        if self.request.method == "GET":
            ctx["discounts"] = Discounts()  # writes build it fresh, after saving
        return ctx


class VehicleTypeViewSet(ManageViewSet):
    queryset = VehicleType.objects.all()
    serializer_class = VehicleTypeManageSerializer


class AddOnViewSet(ManageViewSet):
    queryset = AddOn.objects.prefetch_related("discounts")
    serializer_class = AddOnManageSerializer


class ServiceViewSet(ManageViewSet):
    # DELETE is allowed only for the image action; deleting a service itself is refused below.
    http_method_names = [*ManageViewSet.http_method_names, "delete"]

    def destroy(self, request, *args, **kwargs):
        raise MethodNotAllowed("DELETE")

    def get_queryset(self):
        return ServiceType.objects.prefetch_related("inclusions", "prices", "discounts")

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return ServiceWriteSerializer
        if self.action == "image":
            return ServiceImageSerializer
        return ServiceReadSerializer

    def _read(self, pk):
        service = self.get_queryset().get(pk=pk)  # fresh, so related rows reflect the save
        return ServiceReadSerializer(service, context=self.get_serializer_context()).data

    @extend_schema(responses=ServiceReadSerializer)
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        service = serializer.save()
        return Response(self._read(service.pk), status=201)

    @extend_schema(responses=ServiceReadSerializer)
    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        service = self.get_object()
        serializer = self.get_serializer(service, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(self._read(service.pk))

    @extend_schema(request={"multipart/form-data": ServiceImageSerializer}, responses=ServiceReadSerializer)
    @action(detail=True, methods=["post", "delete"], parser_classes=[MultiPartParser])
    def image(self, request, pk=None):
        """POST a multipart 'image' file to set it, or DELETE to remove it."""
        service = self.get_object()
        if request.method == "DELETE":
            service.image.delete(save=True)
        else:
            serializer = ServiceImageSerializer(service, data=request.data)
            serializer.is_valid(raise_exception=True)
            if service.image:
                service.image.delete(save=False)  # don't leave the old file behind
            serializer.save()
        return Response(self._read(service.pk))


class AllServicesDiscountView(StaffMixin, APIView):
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
