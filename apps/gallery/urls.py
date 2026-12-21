from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("manage/groups", views.GroupViewSet, basename="manage-media-group")
router.register("manage/items", views.ItemViewSet, basename="manage-media-item")

urlpatterns = [
    path("groups/", views.GroupListView.as_view(), name="gallery-groups"),
    path("items/", views.ItemListView.as_view(), name="gallery-items"),
    *router.urls,
]