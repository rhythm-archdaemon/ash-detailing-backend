from django.contrib import admin

from .models import DIYComment, DIYGuide, DIYStep, StepTool


class StepToolInline(admin.TabularInline):
    model = StepTool
    extra = 1


@admin.register(DIYStep)
class DIYStepAdmin(admin.ModelAdmin):
    list_display = ("guide", "position", "title")
    inlines = [StepToolInline]


@admin.register(DIYGuide)
class DIYGuideAdmin(admin.ModelAdmin):
    list_display = ("title", "vehicle_type", "difficulty", "is_published")
    list_filter = ("is_published", "difficulty", "vehicle_type")


admin.site.register(DIYComment)