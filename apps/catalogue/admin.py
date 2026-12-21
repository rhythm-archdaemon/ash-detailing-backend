from django.contrib import admin

from .models import (
    AddOn, Discount, MembershipPlan, Package, PlanPerk, PlanPrice, ServiceInclusion, ServicePrice,
    ServiceType, VehicleType,
)


class ServiceInclusionInline(admin.TabularInline):
    model = ServiceInclusion
    extra = 3


class ServicePriceInline(admin.TabularInline):
    model = ServicePrice
    extra = 0


@admin.register(ServiceType)
class ServiceTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "price_on_request", "display_order", "is_active")
    list_filter = ("kind", "is_active")
    inlines = [ServiceInclusionInline, ServicePriceInline]


class PlanPerkInline(admin.TabularInline):
    model = PlanPerk
    extra = 2


class PlanPriceInline(admin.TabularInline):
    model = PlanPrice
    extra = 0


@admin.register(MembershipPlan)
class MembershipPlanAdmin(admin.ModelAdmin):
    list_display = ("name", "price", "billing_period", "default_discount_percent", "is_active")
    inlines = [PlanPerkInline, PlanPriceInline]


@admin.register(Package)
class PackageAdmin(admin.ModelAdmin):
    list_display = ("name", "bundle_discount_percent", "display_order", "is_active")
    filter_horizontal = ("services", "addons")


admin.site.register(VehicleType)
admin.site.register(AddOn)
admin.site.register(Discount)