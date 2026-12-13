from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("manage/vehicle-types", views.VehicleTypeViewSet, basename="manage-vehicle-type")
router.register("manage/services", views.ServiceViewSet, basename="manage-service")
router.register("manage/addons", views.AddOnViewSet, basename="manage-addon")

urlpatterns = [
    path("options/", views.OptionsView.as_view(), name="catalogue-options"),
    path(
        "manage/discounts/all-services/",
        views.AllServicesDiscountView.as_view(),
        name="manage-all-services-discount",
    ),
    *router.urls,
]
