from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("manage/tools", views.ToolViewSet, basename="manage-tool")
router.register("manage/images", views.ToolImageViewSet, basename="manage-tool-image")

urlpatterns = [
    path("", views.ToolListView.as_view(), name="tools"),
    path("<int:pk>/", views.ToolDetailView.as_view(), name="tool-detail"),
    *router.urls,
]