from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import AddOn, ServiceType, VehicleType
from .services import (
    CatalogueError, check_service_rules, parse_inclusions, save_service, set_discount,
)

ACTIVE_HELP = "Untick to hide this from the booking form. Past bookings are not affected."
ORDER_HELP = "Lower numbers appear first."


class DiscountFormMixin:
    def add_discount_fields(self):
        self.fields["discount_percent"] = forms.DecimalField(
            label="Discount (%)", required=False,
            min_value=Decimal("0.01"), max_value=Decimal("100"), max_digits=5, decimal_places=2,
            help_text="Percentage taken off the price. Leave blank for no discount.",
        )
        self.fields["discount_active"] = forms.BooleanField(
            label="Discount is on", required=False,
            help_text="Untick to switch it off without losing the percentage.",
        )
        if self.instance.pk:
            row = self.instance.discounts.first()
            if row:
                self.initial["discount_percent"] = row.percent
                self.initial["discount_active"] = row.is_active

    def check_discount(self, cleaned):
        if cleaned.get("discount_active") and cleaned.get("discount_percent") is None:
            self.add_error("discount_percent", "Enter a percentage to turn the discount on.")

    def discount_value(self):
        return self.cleaned_data.get("discount_percent"), bool(self.cleaned_data.get("discount_active"))


class VehicleTypeForm(forms.ModelForm):
    class Meta:
        model = VehicleType
        fields = ("name", "display_order", "is_active")
        help_texts = {"display_order": ORDER_HELP, "is_active": ACTIVE_HELP}


class AddOnForm(DiscountFormMixin, forms.ModelForm):
    class Meta:
        model = AddOn
        fields = ("name", "price", "display_order", "is_active")
        help_texts = {"display_order": ORDER_HELP, "is_active": ACTIVE_HELP}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.add_discount_fields()

    def clean(self):
        cleaned = super().clean()
        self.check_discount(cleaned)
        return cleaned

    @transaction.atomic
    def save(self, commit=True):
        addon = super().save(commit=True)
        set_discount(addon, *self.discount_value())
        return addon


class ServiceForm(DiscountFormMixin, forms.ModelForm):
    inclusions_text = forms.CharField(
        label="What's included", required=False,
        widget=forms.Textarea(attrs={"rows": 8, "placeholder": "Hand wash\nInterior vacuum\nWindow cleaning"}),
        help_text="One item per line. Each line is shown as its own bullet on the website.",
    )

    class Meta:
        model = ServiceType
        fields = (
            "name", "summary", "image", "image_alt", "slots_required",
            "price_on_request", "display_order", "is_active",
        )
        labels = {"price_on_request": "Price on request (quoted later)", "slots_required": "Time needed"}
        help_texts = {
            "summary": "Optional one-line intro shown above the bullets.",
            "slots_required": "Each day has a morning and an afternoon slot. 'Full day' blocks both.",
            "price_on_request": "Tick for options like 'Not sure'. The prices below are then ignored.",
            "display_order": ORDER_HELP,
            "is_active": ACTIVE_HELP,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.vehicle_types = list(VehicleType.objects.filter(is_active=True))
        existing = {}
        if self.instance.pk:
            existing = {p.vehicle_type_id: p.price for p in self.instance.prices.all()}
            self.fields["inclusions_text"].initial = "\n".join(self.instance.inclusions.values_list("text", flat=True))

        self.price_field_names = []
        for vt in self.vehicle_types:
            name = f"price_{vt.pk}"
            self.fields[name] = forms.DecimalField(
                label=vt.name, required=False, min_value=0, max_digits=10, decimal_places=2,
                initial=existing.get(vt.pk), widget=forms.NumberInput(attrs={"placeholder": "Not offered"}),
            )
            self.price_field_names.append(name)
        self.add_discount_fields()

    def price_boundfields(self):
        return [self[name] for name in self.price_field_names]

    def clean_inclusions_text(self):
        lines = parse_inclusions(self.cleaned_data["inclusions_text"])
        if any(len(line) > 255 for line in lines):
            raise ValidationError("Each item must be 255 characters or fewer.")
        return lines

    def _form_prices(self, cleaned):
        return {vt.pk: cleaned.get(f"price_{vt.pk}") for vt in self.vehicle_types}

    def clean(self):
        cleaned = super().clean()
        self.check_discount(cleaned)
        in_form = self._form_prices(cleaned)
        others = {}
        if self.instance.pk:  # prices for vehicle types that aren't shown in the form still count
            others = {p.vehicle_type_id: p.price for p in self.instance.prices.all() if p.vehicle_type_id not in in_form}
        try:
            check_service_rules(
                is_active=cleaned.get("is_active"),
                price_on_request=cleaned.get("price_on_request"),
                prices={**others, **in_form},
            )
        except CatalogueError as exc:
            raise ValidationError(str(exc))
        return cleaned

    @transaction.atomic
    def save(self, commit=True):
        """Always saves (details, bullets, prices and discount together); `commit` is ignored."""
        service = super().save(commit=False)
        return save_service(
            service,
            inclusions=self.cleaned_data["inclusions_text"],
            prices=self._form_prices(self.cleaned_data),
            discount=self.discount_value(),
        )


class AllServicesDiscountForm(forms.Form):
    percent = forms.DecimalField(
        required=False, min_value=Decimal("0.01"), max_value=Decimal("100"), max_digits=5, decimal_places=2
    )
    active = forms.BooleanField(required=False)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("active") and cleaned.get("percent") is None:
            self.add_error("percent", "Enter a percentage to turn the discount on.")
        return cleaned