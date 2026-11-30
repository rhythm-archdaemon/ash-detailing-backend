from django.db.models import Prefetch
from rest_framework import generics

from .models import AddOn, ServicePrice, ServiceType
from .serializers import AddOnSerializer, CatalogueServiceSerializer
from .views import PublicView


class CatalogueView(PublicView):
    throttle_scope = "catalogue_read"
    pagination_class = None  # return a plain list even if DRF pagination is enabled globally


class ServiceListView(CatalogueView, generics.ListAPIView):
    serializer_class = CatalogueServiceSerializer

    def get_queryset(self):
        return ServiceType.objects.filter(is_active=True).prefetch_related(
            "inclusions",
            Prefetch(
                "prices",
                queryset=ServicePrice.objects.filter(vehicle_type__is_active=True)
                .select_related("vehicle_type")
                .order_by("vehicle_type__display_order", "vehicle_type__name"),
            ),
        )


class AddOnListView(CatalogueView, generics.ListAPIView):
    serializer_class = AddOnSerializer
    queryset = AddOn.objects.filter(is_active=True)