from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


class CustomUserCreationForm(UserAdmin.add_form):
    class Meta(UserAdmin.add_form.Meta):
        model = User
        fields = ("username", "email")


class CustomUserChangeForm(UserAdmin.form):
    class Meta(UserAdmin.form.Meta):
        model = User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    form = CustomUserChangeForm
    add_form = CustomUserCreationForm
    add_fieldsets = UserAdmin.add_fieldsets + ((None, {"fields": ("email",)}),)
    list_display = ("email", "username", "account_type", "is_staff", "is_active")
    list_filter = ("account_type", "is_staff", "is_active")
    fieldsets = UserAdmin.fieldsets + (("Account", {"fields": ("phone", "account_type")}),)