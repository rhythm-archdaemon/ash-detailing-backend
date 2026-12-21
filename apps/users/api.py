"""Base classes and helpers shared by every API view in the project."""
from django.middleware.csrf import get_token
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import serializers, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, BasePermission, IsAdminUser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

MAX_IMAGE_BYTES = 5 * 1024 * 1024


def check_image_size(image):
    if image.size > MAX_IMAGE_BYTES:
        raise serializers.ValidationError("Images must be 5 MB or smaller.")
    return image


class StaffMixin:
    """Dashboard-admin views: session login (CSRF enforced) and is_staff required."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAdminUser]


class StaffPagination(PageNumberPagination):
    page_size = 20


class PublicMixin:
    """Anonymous, rate-limited views (no session, so no CSRF). Set throttle_scope on the view."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]


class OptionalSessionMixin:
    """Open to guests, but recognises a signed-in session (so members see and get member prices).

    SessionAuthentication only checks CSRF on requests that actually carry a session."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]


class IsMember(BasePermission):
    message = "Sign in with a member account."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user and user.is_authenticated and user.is_active
            and user.account_type == user.AccountType.MEMBER
        )


class MemberMixin:
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsMember]
    throttle_classes = [ScopedRateThrottle]


class CsrfOnlyAuthentication(SessionAuthentication):
    """Checks the CSRF token on requests that have no session yet, like login and sign-up."""

    def authenticate(self, request):
        self.enforce_csrf(request)
        return None


class CsrfView(APIView):
    """Call once on load. Sets the csrftoken cookie and returns the token in the body.

    A frontend on another site can't read the cookie, so it sends this value back in the
    X-CSRFToken header on every POST, PUT, PATCH and DELETE."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=dict)
    def get(self, request):
        return Response({"csrfToken": get_token(request._request)})


class AdminViewSet(StaffMixin, viewsets.ModelViewSet):
    """Admin CRUD without DELETE: retire an item with PATCH {"is_active": false}."""

    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    pagination_class = None  # these lists are small, so return plain arrays


class DeletableAdminViewSet(AdminViewSet):
    """For content that nothing else depends on (gallery, tools, DIY guides)."""

    http_method_names = [*AdminViewSet.http_method_names, "delete"]


class ReadAfterWriteMixin:
    """Create and update validate with the write serializer, then answer with the read serializer,
    loaded fresh so related rows and annotations reflect the save."""

    read_serializer_class = None

    def read_instance(self, pk):
        obj = self.get_queryset().get(pk=pk)
        return self.read_serializer_class(obj, context=self.get_serializer_context()).data

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        obj = serializer.save()
        return Response(self.read_instance(obj.pk), status=201)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        obj = self.get_object()
        serializer = self.get_serializer(obj, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(self.read_instance(obj.pk))


def read_after_write(write, read):
    """Documents the request and response shapes of ReadAfterWriteMixin in the OpenAPI schema."""
    return extend_schema_view(
        create=extend_schema(request=write, responses={201: read}),
        update=extend_schema(request=write, responses=read),
        partial_update=extend_schema(request=write, responses=read),
    )


class ImageActionMixin:
    """POST a multipart image to /{id}/image/ to set it, or DELETE to remove it.

    The viewset's get_serializer_class must return the image-only serializer for action 'image'."""

    image_field = "image"

    @action(detail=True, methods=["post", "delete"], parser_classes=[MultiPartParser], url_path="image")
    def image(self, request, pk=None):
        obj = self.get_object()
        current = getattr(obj, self.image_field)
        if request.method == "DELETE":
            current.delete(save=True)
        else:
            serializer = self.get_serializer(obj, data=request.data)
            serializer.is_valid(raise_exception=True)
            if current:
                current.delete(save=False)  # don't leave the old file behind
            serializer.save()
        return Response(self.read_instance(obj.pk))


class OptionalBooleanField(serializers.BooleanField):
    default_empty_html = serializers.empty