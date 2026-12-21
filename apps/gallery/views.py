from django.db.models import Count, Prefetch, Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.api import DeletableAdminViewSet, PublicMixin, ReadAfterWriteMixin, StaffPagination, read_after_write

from .models import MediaGroup, MediaItem
from .serializers import (
    MediaGroupSerializer, MediaGroupWriteSerializer, MediaItemSerializer, MediaItemWriteSerializer,
)


def grouped(qs):
    """Groups with how many live images and videos each holds."""
    live = Q(items__is_active=True)
    return qs.annotate(
        image_count=Count("items", filter=live & Q(items__media_type="IMAGE")),
        video_count=Count("items", filter=live & Q(items__media_type="VIDEO")),
    )


def filter_items(qs, params):
    if params.get("media_type") in MediaItem.MediaType.values:
        qs = qs.filter(media_type=params["media_type"])
    if params.get("group", "").isdigit():
        qs = qs.filter(groups__pk=params["group"])
    if q := params.get("q", "").strip():
        qs = qs.filter(Q(title__icontains=q) | Q(caption__icontains=q))
    return qs.distinct()


class GalleryPagination(PageNumberPagination):
    page_size = 24


# -- Public --------------------------------------------------------------------


class GroupListView(PublicMixin, APIView):
    throttle_scope = "content_read"

    @extend_schema(responses=MediaGroupSerializer(many=True))
    def get(self, request):
        groups = grouped(MediaGroup.objects.filter(is_active=True))
        return Response(MediaGroupSerializer(groups, many=True).data)


class ItemListView(PublicMixin, generics.ListAPIView):
    """Filter with ?media_type=IMAGE|VIDEO, ?group=<id> and ?q=. Both can be combined."""

    serializer_class = MediaItemSerializer
    pagination_class = GalleryPagination
    throttle_scope = "content_read"

    @extend_schema(
        parameters=[
            OpenApiParameter("media_type", OpenApiTypes.STR, enum=MediaItem.MediaType.values),
            OpenApiParameter("group", OpenApiTypes.INT),
            OpenApiParameter("q", OpenApiTypes.STR),
        ]
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        qs = MediaItem.objects.filter(is_active=True).prefetch_related(
            Prefetch("groups", queryset=MediaGroup.objects.filter(is_active=True))
        )
        return filter_items(qs, self.request.query_params)


# -- Manage (admins only) --------------------------------------------------------


@read_after_write(MediaGroupWriteSerializer, MediaGroupSerializer)
class GroupViewSet(ReadAfterWriteMixin, DeletableAdminViewSet):
    """Deleting a group leaves its items in place."""

    read_serializer_class = MediaGroupSerializer

    def get_queryset(self):
        return grouped(MediaGroup.objects.all())

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return MediaGroupWriteSerializer
        return MediaGroupSerializer


@read_after_write(MediaItemWriteSerializer, MediaItemSerializer)
class ItemViewSet(ReadAfterWriteMixin, DeletableAdminViewSet):
    """Send JSON for videos, or multipart (with an 'image' file) for images."""

    read_serializer_class = MediaItemSerializer
    pagination_class = StaffPagination

    def get_queryset(self):
        qs = MediaItem.objects.prefetch_related("groups")
        params = self.request.query_params
        if params.get("is_active") in ("true", "false"):
            qs = qs.filter(is_active=params["is_active"] == "true")
        return filter_items(qs, params)

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return MediaItemWriteSerializer
        return MediaItemSerializer

    def perform_destroy(self, instance):
        if instance.image:
            instance.image.delete(save=False)
        instance.delete()