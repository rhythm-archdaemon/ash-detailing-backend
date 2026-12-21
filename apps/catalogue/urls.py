from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("manage/vehicle-types", views.VehicleTypeViewSet, basename="manage-vehicle-type")
router.register("manage/services", views.ServiceViewSet, basename="manage-service")
router.register("manage/packages", views.PackageViewSet, basename="manage-package")
router.register("manage/addons", views.AddOnViewSet, basename="manage-addon")
router.register("manage/plans", views.PlanViewSet, basename="manage-plan")

urlpatterns = [
    path("options/", views.OptionsView.as_view(), name="catalogue-options"),
    path("categories/", views.CategoriesView.as_view(), name="catalogue-categories"),
    path("services/", views.ServiceListView.as_view(), name="catalogue-services"),
    path("packages/", views.PackageListView.as_view(), name="catalogue-packages"),
    path("plans/", views.PlanListView.as_view(), name="catalogue-plans"),
    path("manage/discounts/all-services/", views.AllServicesDiscountView.as_view(),
         name="manage-all-services-discount"),
    *router.urls,
]