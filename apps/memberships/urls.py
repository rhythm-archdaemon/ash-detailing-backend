from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("manage/memberships", views.MembershipAdminViewSet, basename="manage-membership")

urlpatterns = [
    path("me/", views.MyMembershipView.as_view(), name="membership-me"),
    path("subscribe/", views.SubscribeView.as_view(), name="membership-subscribe"),
    path("cancel/", views.CancelView.as_view(), name="membership-cancel"),
    *router.urls,
]