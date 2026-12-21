from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("manage/guides", views.GuideViewSet, basename="manage-diy-guide")
router.register("manage/comments", views.CommentViewSet, basename="manage-diy-comment")

urlpatterns = [
    path("guides/", views.GuideListView.as_view(), name="diy-guides"),
    path("guides/<int:pk>/", views.GuideDetailView.as_view(), name="diy-guide-detail"),
    path("guides/<int:guide_id>/comments/", views.CommentListCreateView.as_view(), name="diy-guide-comments"),
    *router.urls,
]