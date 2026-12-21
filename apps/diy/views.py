from django.db.models import Count, Prefetch, Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import SAFE_METHODS, AllowAny
from rest_framework.throttling import ScopedRateThrottle

from apps.users.api import (
    AdminViewSet, DeletableAdminViewSet, ImageActionMixin, IsMember, PublicMixin, ReadAfterWriteMixin,
    StaffPagination, read_after_write,
)

from .models import DIYComment, DIYGuide, DIYStep, StepTool
from .serializers import (
    CommentAdminSerializer, CommentSerializer, GuideCoverSerializer, GuideDetailSerializer,
    GuideListSerializer, GuideManageReadSerializer, GuideWriteSerializer,
)


def _steps_prefetch():
    return Prefetch(
        "steps",
        queryset=DIYStep.objects.prefetch_related(
            Prefetch(
                "tool_uses",
                queryset=StepTool.objects.select_related("tool").prefetch_related("tool__images", "tool__links"),
            )
        ),
    )


def _filter(qs, params):
    if params.get("vehicle_type", "").isdigit():  # guides for that vehicle, plus the all-vehicle ones
        qs = qs.filter(Q(vehicle_type_id=params["vehicle_type"]) | Q(vehicle_type__isnull=True))
    if params.get("difficulty") in DIYGuide.Difficulty.values:
        qs = qs.filter(difficulty=params["difficulty"])
    if params.get("tool", "").isdigit():
        qs = qs.filter(pk__in=StepTool.objects.filter(tool_id=params["tool"]).values("step__guide_id"))
    if q := params.get("q", "").strip():
        qs = qs.filter(Q(title__icontains=q) | Q(summary__icontains=q))
    return qs


# -- Public --------------------------------------------------------------------


class GuideListView(PublicMixin, generics.ListAPIView):
    serializer_class = GuideListSerializer
    pagination_class = None
    throttle_scope = "content_read"

    @extend_schema(
        parameters=[
            OpenApiParameter("vehicle_type", OpenApiTypes.INT),
            OpenApiParameter("difficulty", OpenApiTypes.STR, enum=DIYGuide.Difficulty.values),
            OpenApiParameter("tool", OpenApiTypes.INT, description="Only guides that use this tool"),
            OpenApiParameter("q", OpenApiTypes.STR),
        ]
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        qs = DIYGuide.objects.filter(is_published=True).select_related("vehicle_type")
        qs = qs.annotate(step_count=Count("steps", distinct=True))
        return _filter(qs, self.request.query_params)


class GuideDetailView(PublicMixin, generics.RetrieveAPIView):
    serializer_class = GuideDetailSerializer
    throttle_scope = "content_read"

    def get_queryset(self):
        return (
            DIYGuide.objects.filter(is_published=True)
            .select_related("vehicle_type")
            .prefetch_related(_steps_prefetch())
            .annotate(
                step_count=Count("steps", distinct=True),
                comment_count=Count("comments", filter=Q(comments__status="APPROVED"), distinct=True),
            )
        )


class CommentListCreateView(generics.ListCreateAPIView):
    """Anyone can read approved comments. Signed-in members can post; staff approve them first."""

    serializer_class = CommentSerializer
    authentication_classes = [SessionAuthentication]
    throttle_classes = [ScopedRateThrottle]
    pagination_class = None

    @property
    def throttle_scope(self):
        return "content_read" if self.request.method in SAFE_METHODS else "diy_comment"

    def get_permissions(self):
        return [AllowAny()] if self.request.method in SAFE_METHODS else [IsMember()]

    def _guide(self):
        return generics.get_object_or_404(DIYGuide, pk=self.kwargs["guide_id"], is_published=True)

    def get_queryset(self):
        return DIYComment.objects.filter(
            guide_id=self.kwargs["guide_id"], guide__is_published=True, status=DIYComment.Status.APPROVED
        ).select_related("author")

    def perform_create(self, serializer):
        serializer.save(guide=self._guide(), author=self.request.user)


# -- Manage (admins only) --------------------------------------------------------


@read_after_write(GuideWriteSerializer, GuideManageReadSerializer)
class GuideViewSet(ReadAfterWriteMixin, ImageActionMixin, DeletableAdminViewSet):
    read_serializer_class = GuideManageReadSerializer
    image_field = "cover_image"
    pagination_class = StaffPagination

    def get_queryset(self):
        qs = (
            DIYGuide.objects.select_related("vehicle_type")
            .prefetch_related(_steps_prefetch())
            .annotate(
                step_count=Count("steps", distinct=True),
                comment_count=Count("comments", filter=Q(comments__status="APPROVED"), distinct=True),
            )
        )
        if self.request.query_params.get("is_published") in ("true", "false"):
            qs = qs.filter(is_published=self.request.query_params["is_published"] == "true")
        return _filter(qs, self.request.query_params)

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return GuideWriteSerializer
        if self.action == "image":
            return GuideCoverSerializer
        return GuideManageReadSerializer


class CommentViewSet(AdminViewSet):
    """Review member comments: PATCH {"status": "APPROVED" | "HIDDEN"}, or DELETE."""

    http_method_names = ["get", "patch", "delete", "head", "options"]
    serializer_class = CommentAdminSerializer
    pagination_class = StaffPagination

    def get_queryset(self):
        qs = DIYComment.objects.select_related("guide", "author")
        if self.request.query_params.get("status") in DIYComment.Status.values:
            qs = qs.filter(status=self.request.query_params["status"])
        return qs