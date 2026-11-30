from django.urls import path

from .catalogue_views import AddOnListView, ServiceListView

urlpatterns = [
    path("services/", ServiceListView.as_view(), name="catalogue-services"),
    path("addons/", AddOnListView.as_view(), name="catalogue-addons"),
]