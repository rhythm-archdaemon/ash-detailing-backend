from django.contrib.auth import authenticate, login, logout, password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .api import CsrfOnlyAuthentication
from .models import FieldStaffProfile, User


class AccountSerializer(serializers.ModelSerializer):
    is_admin = serializers.BooleanField(source="is_staff", read_only=True)
    field_staff = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "email", "first_name", "last_name", "phone", "account_type", "is_admin", "field_staff")
        read_only_fields = fields

    def get_field_staff(self, user) -> dict | None:
        profile = getattr(user, "field_profile", None)
        return {"location": profile.location, "status": profile.status} if profile else None


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists() or User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def validate(self, attrs):
        candidate = User(username=attrs["email"], email=attrs["email"], first_name=attrs["first_name"])
        try:
            password_validation.validate_password(attrs["password"], candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from exc
        return attrs


class StaffRegisterSerializer(RegisterSerializer):
    location = serializers.CharField(max_length=120)
    service_area = serializers.CharField(required=False, allow_blank=True, default="")


def create_account(data, account_type):
    with transaction.atomic():
        user = User.objects.create_user(
            username=data["email"], email=data["email"], password=data["password"],
            first_name=data["first_name"], last_name=data["last_name"], phone=data["phone"],
            account_type=account_type,
        )
        if account_type == User.AccountType.FIELD_STAFF:
            FieldStaffProfile.objects.create(
                user=user, location=data["location"], service_area=data["service_area"]
            )
    return user


class _RegisterBase(APIView):
    authentication_classes = [CsrfOnlyAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "account_register"
    serializer_class = None
    account_type = None

    def _register(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = create_account(serializer.validated_data, self.account_type)
        return Response(AccountSerializer(user).data, status=status.HTTP_201_CREATED)


class RegisterMemberView(_RegisterBase):
    serializer_class = RegisterSerializer
    account_type = User.AccountType.MEMBER

    @extend_schema(request=RegisterSerializer, responses={201: AccountSerializer})
    def post(self, request):
        return self._register(request)


class RegisterFieldStaffView(_RegisterBase):
    serializer_class = StaffRegisterSerializer
    account_type = User.AccountType.FIELD_STAFF

    @extend_schema(request=StaffRegisterSerializer, responses={201: AccountSerializer})
    def post(self, request):
        return self._register(request)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class LoginView(APIView):
    authentication_classes = [CsrfOnlyAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "account_login"

    @extend_schema(request=LoginSerializer, responses=AccountSerializer)
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request._request,
            username=serializer.validated_data["email"].strip().lower(),
            password=serializer.validated_data["password"],
        )
        if user is None:  # one message for every failure
            return Response({"detail": "Invalid email or password."}, status=status.HTTP_400_BAD_REQUEST)
        login(request._request, user)
        return Response(AccountSerializer(user).data)


class LogoutView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=AccountSerializer)
    def get(self, request):
        return Response(AccountSerializer(request.user).data)