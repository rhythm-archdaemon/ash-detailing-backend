import re

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.bookings.models import AddOn, ServiceInclusion, ServicePrice, ServiceType, VehicleType
from django.db.models import Q

from apps.bookings.models import (
    FULL_DAY, SINGLE_SLOTS, SLOT_CHOICES, AddOn, Booking, ServiceInclusion, ServicePrice, ServiceType, VehicleType,
)
from apps.bookings.services import quote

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
        fields = (
            "name", "summary", "image", "image_alt",
            "slots_required", "price_on_request", "display_order", "is_active",
        )
        labels = {"price_on_request": "Price on request (quoted later)", "slots_required": "Time needed"}
        help_texts = {
            "summary": "Optional one-line intro shown above the bullets.",
            "image_alt": "Describe the image for screen readers, e.g. 'A freshly cleaned car interior'.",
            "slots_required": "Each day has a morning and an afternoon slot. 'Full day' blocks both.",
            "price_on_request": "Tick for options like 'Not sure'. The prices below are then ignored.",
            "display_order": ORDER_HELP,
            "is_active": ACTIVE_HELP,
        }
        widgets = {"image": forms.ClearableFileInput(attrs={"accept": "image/*"})}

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


class BookingForm(forms.ModelForm):
    """Staff create/edit form, for bookings confirmed by phone or taken in person."""

    status = forms.ChoiceField(
        choices=[(Booking.Status.PENDING, "Pending"), (Booking.Status.CONFIRMED, "Confirmed")],
        help_text="Choose Confirmed if you've already agreed this with the customer.",
    )
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    slot = forms.ChoiceField(
        choices=[("", "Not needed (full-day service)"), *SLOT_CHOICES],
        required=False,
        label="Time slot",
    )
    addons = forms.ModelMultipleChoiceField(
        queryset=AddOn.objects.none(), required=False, widget=forms.CheckboxSelectMultiple
    )
    total_price = forms.DecimalField(
        required=False, min_value=0, max_digits=10, decimal_places=2,
        help_text="Leave unchanged to follow the catalogue price. Type an amount to set the price you agreed.",
    )

    class Meta:
        model = Booking
        fields = (
            "status", "date", "slot", "service_type", "vehicle_type", "addons",
            "customer_name", "customer_email", "customer_phone", "address",
            "notes", "admin_notes", "total_price",
        )
        widgets = {
            "address": forms.Textarea(attrs={"rows": 3}),
            "notes": forms.Textarea(attrs={"rows": 3}),
            "admin_notes": forms.Textarea(attrs={"rows": 3}),
        }

    PRICING_FIELDS = {"service_type", "vehicle_type", "addons"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        booking = self.instance
        self.creating = booking.pk is None

        def usable(model, current_ids):
            # Active items, plus whatever this booking already uses (even if since deactivated).
            return model.objects.filter(Q(is_active=True) | Q(pk__in=list(current_ids)))

        self.fields["service_type"].queryset = usable(
            ServiceType, [booking.service_type_id] if booking.service_type_id else []
        )
        self.fields["vehicle_type"].queryset = usable(
            VehicleType, [booking.vehicle_type_id] if booking.vehicle_type_id else []
        )
        self.fields["addons"].queryset = usable(
            AddOn, booking.addons.values_list("pk", flat=True) if booking.pk else []
        )
        if not self.creating:
            del self.fields["status"]  # use the Confirm / Reject / Cancel buttons on the detail page

    def clean(self):
        cleaned = super().clean()
        service, vehicle = cleaned.get("service_type"), cleaned.get("vehicle_type")

        if service:
            if service.is_full_day:
                cleaned["slot"] = FULL_DAY
            elif cleaned.get("slot") not in SINGLE_SLOTS:
                self.add_error("slot", "Choose morning or afternoon.")

        if service and vehicle and (self.creating or self.PRICING_FIELDS & set(self.changed_data)):
            try:
                quote(service, vehicle, cleaned.get("addons") or [])
            except ValueError as exc:
                self.add_error("vehicle_type", str(exc))
        return cleaned

    @transaction.atomic
    def save(self, commit=True):
        """Always saves (booking and add-ons together); `commit` is ignored."""
        booking = super().save(commit=False)
        cleaned = self.cleaned_data

        if self.creating or self.PRICING_FIELDS & set(self.changed_data):
            service_price, addons_price, computed = quote(
                booking.service_type, booking.vehicle_type, cleaned.get("addons") or []
            )
            booking.service_price, booking.addons_price = service_price, addons_price
            if "total_price" not in self.changed_data:  # staff didn't type a price: follow the catalogue
                booking.total_price = computed

        booking.save()
        self.save_m2m()
        return booking