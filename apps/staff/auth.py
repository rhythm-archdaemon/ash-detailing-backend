from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.users.api import CsrfOnlyAuthentication, CsrfView, StaffMixin  # noqa: F401


class MeSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    email = serializers.EmailField()


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)


# class CsrfOnlyAuthentication(SessionAuthentication):
#     """Checks the CSRF token on requests that have no session yet, like login."""

#     def authenticate(self, request):
#         self.enforce_csrf(request)
#         return None


# class CsrfView(APIView):
#     """Call once on load. Sets the csrftoken cookie and returns the token in the body.

#     A frontend on another site can't read the cookie, so it sends this value back in the
#     X-CSRFToken header on every POST, PUT, PATCH and DELETE."""

#     authentication_classes = []
#     permission_classes = [AllowAny]

#     @extend_schema(responses=dict)
#     def get(self, request):
#         return Response({"csrfToken": get_token(request._request)})


class LoginView(APIView):
    authentication_classes = [CsrfOnlyAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "staff_login"

    @extend_schema(request=LoginSerializer, responses=MeSerializer)
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(request._request, **serializer.validated_data)
        # One message for every failure, so the form doesn't reveal which usernames exist
        if user is None or not user.is_staff:
            return Response(
                {"detail": "Invalid username or password."}, status=status.HTTP_400_BAD_REQUEST
            )
        login(request._request, user)
        return Response(MeSerializer(user).data)


class LogoutView(StaffMixin, APIView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(StaffMixin, APIView):
    @extend_schema(responses=MeSerializer)
    def get(self, request):
        return Response(MeSerializer(request.user).data)
