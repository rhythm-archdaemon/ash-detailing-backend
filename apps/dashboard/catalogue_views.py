from django.contrib import messages
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Count, Max, Min
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, ListView, UpdateView

from apps.bookings.models import AddOn, ServiceType, VehicleType

from .forms import AddOnForm, ServiceForm, VehicleTypeForm
from .views import StaffRequiredMixin


# ---- Lists ---------------------------------------------------------------

class ServiceListView(StaffRequiredMixin, ListView):
    template_name = "dashboard/catalogue/service_list.html"
    context_object_name = "services"

    def get_queryset(self):
        # order_by is explicit: Meta.ordering is ignored on aggregated queries.
        return (
            ServiceType.objects.annotate(
                min_price=Min("prices__price"),
                max_price=Max("prices__price"),
                inclusion_count=Count("inclusions", distinct=True),
            )
            .order_by("display_order", "name")
        )


class VehicleListView(StaffRequiredMixin, ListView):
    template_name = "dashboard/catalogue/vehicle_list.html"
    context_object_name = "vehicles"
    queryset = VehicleType.objects.all()


class AddOnListView(StaffRequiredMixin, ListView):
    template_name = "dashboard/catalogue/addon_list.html"
    context_object_name = "addons"
    queryset = AddOn.objects.all()


# ---- Create / edit -------------------------------------------------------

class CatalogueFormMixin(StaffRequiredMixin, SuccessMessageMixin):
    template_name = "dashboard/catalogue/form.html"
    noun = ""
    list_label = ""
    list_url_name = ""
    success_message = "Saved “%(name)s”."

    def get_success_url(self):
        return reverse(self.list_url_name)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(
            noun=self.noun,
            list_label=self.list_label,
            list_url=reverse(self.list_url_name),
            is_edit=getattr(self, "object", None) is not None,
        )
        return ctx


class ServiceFormConfig:
    model = ServiceType
    form_class = ServiceForm
    template_name = "dashboard/catalogue/service_form.html"
    noun = "service"
    list_label = "Services & prices"
    list_url_name = "dashboard:service-list"


class ServiceCreateView(ServiceFormConfig, CatalogueFormMixin, CreateView):
    pass


class ServiceEditView(ServiceFormConfig, CatalogueFormMixin, UpdateView):
    pass


class VehicleFormConfig:
    model = VehicleType
    form_class = VehicleTypeForm
    noun = "vehicle type"
    list_label = "Vehicle types"
    list_url_name = "dashboard:vehicle-list"


class VehicleCreateView(VehicleFormConfig, CatalogueFormMixin, CreateView):
    pass


class VehicleEditView(VehicleFormConfig, CatalogueFormMixin, UpdateView):
    pass


class AddOnFormConfig:
    model = AddOn
    form_class = AddOnForm
    noun = "add-on"
    list_label = "Add-ons"
    list_url_name = "dashboard:addon-list"


class AddOnCreateView(AddOnFormConfig, CatalogueFormMixin, CreateView):
    pass


class AddOnEditView(AddOnFormConfig, CatalogueFormMixin, UpdateView):
    pass


# ---- Activate / deactivate (there is no hard delete) ---------------------

class ToggleActiveView(StaffRequiredMixin, View):
    http_method_names = ["post"]
    model = None
    redirect_name = ""

    def post(self, request, pk):
        obj = get_object_or_404(self.model, pk=pk)
        obj.is_active = not obj.is_active
        obj.save(update_fields=["is_active"])
        state = "active again" if obj.is_active else "hidden from the booking form"
        messages.success(request, f"“{obj}” is now {state}.")
        return redirect(self.redirect_name)


class ServiceToggleView(ToggleActiveView):
    model = ServiceType
    redirect_name = "dashboard:service-list"


class VehicleToggleView(ToggleActiveView):
    model = VehicleType
    redirect_name = "dashboard:vehicle-list"


class AddOnToggleView(ToggleActiveView):
    model = AddOn
    redirect_name = "dashboard:addon-list"