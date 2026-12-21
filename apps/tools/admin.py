from django.contrib import admin

from .models import Tool, ToolImage, ToolLink


class ToolLinkInline(admin.TabularInline):
    model = ToolLink
    extra = 1


class ToolImageInline(admin.TabularInline):
    model = ToolImage
    extra = 1


@admin.register(Tool)
class ToolAdmin(admin.ModelAdmin):
    list_display = ("name", "brand", "rating", "is_active")
    inlines = [ToolLinkInline, ToolImageInline]