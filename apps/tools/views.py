from django.db.models import Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics

from apps.users.api import DeletableAdminViewSet, PublicMixin, ReadAfterWriteMixin, read_after_write

from .models import Tool, ToolImage
from .serializers import ToolImageManageSerializer, ToolSerializer, ToolWriteSerializer

ORDERINGS = {"name": "name", "-rating": "-rating", "rating": "rating"}


def _tools():
    return Tool.objects.prefetch_related("images", "links")


class ToolListView(PublicMixin, generics.ListAPIView):
    serializer_class = ToolSerializer
    pagination_class = None
    throttle_scope = "content_read"

    @extend_schema(
        parameters=[
            OpenApiParameter("q", OpenApiTypes.STR),
            OpenApiParameter("min_rating", OpenApiTypes.NUMBER),
            OpenApiParameter("ordering", OpenApiTypes.STR, enum=list(ORDERINGS)),
        ]
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        qs = _tools().filter(is_active=True)
        params = self.request.query_params
        if q := params.get("q", "").strip():
            qs = qs.filter(Q(name__icontains=q) | Q(summary__icontains=q) | Q(brand__icontains=q))
        try:
            if params.get("min_rating"):
                qs = qs.filter(rating__gte=float(params["min_rating"]))
        except ValueError:
            pass
        if params.get("ordering") in ORDERINGS:
            qs = qs.order_by(ORDERINGS[params["ordering"]], "name")
        return qs


class ToolDetailView(PublicMixin, generics.RetrieveAPIView):
    serializer_class = ToolSerializer
    throttle_scope = "content_read"

    def get_queryset(self):
        return _tools().filter(is_active=True)


@read_after_write(ToolWriteSerializer, ToolSerializer)
class ToolViewSet(ReadAfterWriteMixin, DeletableAdminViewSet):
    """Deleting a tool also removes it from the DIY guide steps that use it."""

    read_serializer_class = ToolSerializer

    def get_queryset(self):
        return _tools()

    def get_serializer_class(self):
        return ToolWriteSerializer if self.action in ("create", "update", "partial_update") else ToolSerializer


class ToolImageViewSet(DeletableAdminViewSet):
    serializer_class = ToolImageManageSerializer

    def get_queryset(self):
        qs = ToolImage.objects.all()
        if self.request.query_params.get("tool", "").isdigit():
            qs = qs.filter(tool_id=self.request.query_params["tool"])
        return qs

    def perform_destroy(self, instance):
        instance.image.delete(save=False)
        instance.delete()