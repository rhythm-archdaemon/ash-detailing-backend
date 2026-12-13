from django.contrib import admin

from .models import AddOn, Discount, ServiceInclusion, ServicePrice, ServiceType, VehicleType


class ServiceInclusionInline(admin.TabularInline):
    model = ServiceInclusion
    extra = 3
    fields = ("text", "display_order")


class ServicePriceInline(admin.TabularInline):
    model = ServicePrice
    extra = 0


@admin.register(ServiceType)
class ServiceTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "slots_required", "price_on_request", "display_order", "is_active")
    list_editable = ("display_order", "is_active")
    inlines = [ServiceInclusionInline, ServicePriceInline]


@admin.register(VehicleType)
class VehicleTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "display_order", "is_active")
    list_editable = ("display_order", "is_active")


@admin.register(AddOn)
class AddOnAdmin(admin.ModelAdmin):
    list_display = ("name", "price", "display_order", "is_active")
    list_editable = ("price", "display_order", "is_active")


@admin.register(Discount)
class DiscountAdmin(admin.ModelAdmin):
    list_display = ("__str__", "scope", "percent", "is_active", "updated_at")
    list_filter = ("scope", "is_active")
