import re

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.bookings.models import AddOn, ServiceInclusion, ServicePrice, ServiceType, VehicleType

ACTIVE_HELP = "Untick to hide this from the booking form. Past bookings are not affected."
ORDER_HELP = "Lower numbers appear first."
_BULLET = re.compile(r"^[-*\u2022]\s+")


class StaffAuthenticationForm(AuthenticationForm):
    """Only staff accounts may sign in to the dashboard."""

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_staff:
            raise ValidationError("This account does not have dashboard access.", code="no_access")


class VehicleTypeForm(forms.ModelForm):
    class Meta:
        model = VehicleType
        fields = ("name", "display_order", "is_active")
        help_texts = {"display_order": ORDER_HELP, "is_active": ACTIVE_HELP}


class AddOnForm(forms.ModelForm):
    class Meta:
        model = AddOn
        fields = ("name", "price", "display_order", "is_active")
        help_texts = {"display_order": ORDER_HELP, "is_active": ACTIVE_HELP}


class ServiceForm(forms.ModelForm):
    inclusions_text = forms.CharField(
        label="What's included",
        required=False,
        widget=forms.Textarea(attrs={"rows": 8, "placeholder": "Hand wash\nInterior vacuum\nWindow cleaning"}),
        help_text="One item per line. Each line is shown as its own bullet on the website.",
    )

    class Meta:
        model = ServiceType
        fields = ("name", "summary", "price_on_request", "display_order", "is_active")
        labels = {"price_on_request": "Price on request (quoted later)"}
        help_texts = {
            "summary": "Optional one-line intro shown above the bullets.",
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
            self.fields["inclusions_text"].initial = "\n".join(
                self.instance.inclusions.values_list("text", flat=True)
            )

        self.price_field_names = []
        for vt in self.vehicle_types:
            name = f"price_{vt.pk}"
            self.fields[name] = forms.DecimalField(
                label=vt.name,
                required=False,
                min_value=0,
                max_digits=10,
                decimal_places=2,
                initial=existing.get(vt.pk),
                widget=forms.NumberInput(attrs={"placeholder": "Not offered"}),
            )
            self.price_field_names.append(name)

    def price_boundfields(self):
        return [self[name] for name in self.price_field_names]

    def clean_inclusions_text(self):
        lines = [_BULLET.sub("", line.strip()) for line in self.cleaned_data["inclusions_text"].splitlines()]
        lines = [line for line in lines if line]
        if any(len(line) > 255 for line in lines):
            raise forms.ValidationError("Each item must be 255 characters or fewer.")
        return lines

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("is_active") and not cleaned.get("price_on_request"):
            if not any(cleaned.get(n) is not None for n in self.price_field_names):
                raise forms.ValidationError(
                    "An active service needs a price for at least one vehicle type, "
                    "or tick 'Price on request'."
                )
        return cleaned

    @transaction.atomic
    def save(self, commit=True):
        """Always saves (details, bullets and prices together); `commit` is ignored."""
        service = super().save(commit=True)

        service.inclusions.all().delete()
        ServiceInclusion.objects.bulk_create(
            ServiceInclusion(service_type=service, text=text, display_order=i)
            for i, text in enumerate(self.cleaned_data["inclusions_text"])
        )

        for vt in self.vehicle_types:
            value = self.cleaned_data.get(f"price_{vt.pk}")
            if value is None:
                ServicePrice.objects.filter(service_type=service, vehicle_type=vt).delete()
            else:
                ServicePrice.objects.update_or_create(
                    service_type=service, vehicle_type=vt, defaults={"price": value}
                )
        return service