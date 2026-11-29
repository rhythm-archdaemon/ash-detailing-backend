from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.views import LoginView
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views import View
from django.contrib.messages.views import SuccessMessageMixin
from django.urls import reverse
from django.views.generic import CreateView, DetailView, ListView, TemplateView, UpdateView

from apps.bookings.models import BookedSlot, Booking, occupied_slots

from .forms import BookingForm, StaffAuthenticationForm


Status = Booking.Status

CHART_RANGES = (7, 30, 90)

# action -> (required current status, new status, past-tense verb)
TRANSITIONS = {
    "confirm": (Status.PENDING, Status.CONFIRMED, "confirmed"),
    "reject": (Status.PENDING, Status.REJECTED, "rejected"),
    "cancel": (Status.CONFIRMED, Status.CANCELLED, "cancelled"),
}


class StaffRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Anonymous users go to the login page; signed-in non-staff get a 403."""

    def test_func(self):
        return self.request.user.is_staff


class StaffLoginView(LoginView):
    template_name = "dashboard/login.html"
    authentication_form = StaffAuthenticationForm
    redirect_authenticated_user = True


class HomeView(StaffRequiredMixin, TemplateView):
    template_name = "dashboard/home.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        today = timezone.localdate()
        bookings = Booking.objects.select_related("service_type", "vehicle_type")
        pending = bookings.filter(status=Status.PENDING)
        upcoming = bookings.filter(status=Status.CONFIRMED, date__gte=today).order_by("date")
        ctx.update(
            pending_count=pending.count(),
            upcoming_count=upcoming.count(),
            today_count=upcoming.filter(date=today).count(),
            pending_list=pending.order_by("date", "created_at")[:10],
            upcoming_list=upcoming[:10],
        )
        return ctx


class BookingListView(StaffRequiredMixin, ListView):
    template_name = "dashboard/booking_list.html"
    context_object_name = "bookings"
    paginate_by = 20

    def get_queryset(self):
        qs = Booking.objects.select_related("service_type", "vehicle_type")
        status = self.request.GET.get("status", "")
        if status in Status.values:
            qs = qs.filter(status=status)
        q = self.request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(
                Q(reference__icontains=q)
                | Q(customer_name__icontains=q)
                | Q(customer_email__icontains=q)
                | Q(customer_phone__icontains=q)
            )
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        params.pop("page", None)
        ctx.update(
            statuses=Status.choices,
            current_status=self.request.GET.get("status", ""),
            q=self.request.GET.get("q", ""),
            querystring=params.urlencode(),
        )
        return ctx


class BookingDetailView(StaffRequiredMixin, DetailView):
    template_name = "dashboard/booking_detail.html"
    context_object_name = "booking"

    def get_queryset(self):
        return Booking.objects.select_related("service_type", "vehicle_type").prefetch_related("addons")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        booking = self.object
        ctx["same_date"] = (
            Booking.objects.filter(date=booking.date, status__in=[Status.PENDING, Status.CONFIRMED])
            .exclude(pk=booking.pk)
            .select_related("service_type")
        )
        ctx["slot_taken"] = (
            BookedSlot.objects.filter(date=booking.date, slot__in=occupied_slots(booking.slot))
            .exclude(booking=booking)
            .exists()
        )
        return ctx


class BookingActionView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk, action):
        required, new_status, verb = TRANSITIONS[action]
        try:
            with transaction.atomic():
                booking = get_object_or_404(Booking.objects.select_for_update(), pk=pk)
                if booking.status != required:
                    messages.error(request, f"Only {required.label.lower()} bookings can be {verb}.")
                    return redirect("dashboard:booking-detail", pk=pk)
                booking.status = new_status
                booking.save(update_fields=["status", "updated_at"])
        except IntegrityError:  # the unique "one confirmed booking per date" constraint
            messages.error(request, "That time is already taken by another confirmed booking.")
        else:
            messages.success(request, f"Booking {booking.reference} {verb}.")
        return redirect("dashboard:booking-detail", pk=pk)


class BookingNotesView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        booking = get_object_or_404(Booking, pk=pk)
        booking.admin_notes = request.POST.get("admin_notes", "").strip()
        booking.save(update_fields=["admin_notes", "updated_at"])
        messages.success(request, "Notes saved.")
        return redirect("dashboard:booking-detail", pk=pk)

class BookingFormMixin(StaffRequiredMixin, SuccessMessageMixin):
    model = Booking
    form_class = BookingForm
    template_name = "dashboard/booking_form.html"
    success_message = "Booking saved."

    def get_success_url(self):
        return reverse("dashboard:booking-detail", args=[self.object.pk])

    def form_valid(self, form):
        try:
            return super().form_valid(form)
        except IntegrityError:  # someone confirmed an overlapping slot a moment ago
            form.add_error(None, "That time was just taken by another confirmed booking.")
            return self.form_invalid(form)


class BookingCreateView(BookingFormMixin, CreateView):
    def get_initial(self):
        return {"status": Booking.Status.CONFIRMED}


class BookingEditView(BookingFormMixin, UpdateView):
    pass

def requests_per_day(days):
    """Bookings created per day (and how many of those are confirmed now), zero-filled."""
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    rows = (
        Booking.objects.filter(created_at__date__gte=start)
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(total=Count("id"), confirmed=Count("id", filter=Q(status=Status.CONFIRMED)))
        .order_by()
    )
    by_day = {r["day"]: r for r in rows}
    labels, total, confirmed = [], [], []
    for i in range(days):
        day = start + timedelta(days=i)
        row = by_day.get(day)
        labels.append(day.strftime("%d %b"))
        total.append(row["total"] if row else 0)
        confirmed.append(row["confirmed"] if row else 0)
    return {"labels": labels, "total": total, "confirmed": confirmed}


class HomeView(StaffRequiredMixin, TemplateView):
    template_name = "dashboard/home.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        today = timezone.localdate()

        try:
            days = int(self.request.GET.get("range", 30))
        except ValueError:
            days = 30
        if days not in CHART_RANGES:
            days = 30

        bookings = Booking.objects.select_related("service_type", "vehicle_type")
        pending = bookings.filter(status=Status.PENDING)
        upcoming = bookings.filter(status=Status.CONFIRMED, date__gte=today).order_by("date")
        chart = requests_per_day(days)

        ctx.update(
            pending_count=pending.count(),
            upcoming_count=upcoming.count(),
            today_count=upcoming.filter(date=today).count(),
            pending_list=pending.order_by("date", "created_at")[:10],
            upcoming_list=upcoming[:10],
            chart=chart,
            range_days=days,
            ranges=CHART_RANGES,
            period_total=sum(chart["total"]),
            period_confirmed=sum(chart["confirmed"]),
        )
        return ctx