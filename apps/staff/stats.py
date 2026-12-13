from datetime import timedelta

from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.bookings.models import Booking

CHART_RANGES = (7, 30, 90)


def requests_per_day(days):
    """Bookings created per day (and how many of those are confirmed now), zero-filled."""
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    rows = (
        Booking.objects.filter(created_at__date__gte=start)
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(
            total=Count("id"),
            confirmed=Count("id", filter=Q(status=Booking.Status.CONFIRMED)),
        )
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


def dashboard_summary(days):
    today = timezone.localdate()
    upcoming = Booking.objects.filter(status=Booking.Status.CONFIRMED, date__gte=today)
    chart = requests_per_day(days)
    return {
        "pending_count": Booking.objects.filter(status=Booking.Status.PENDING).count(),
        "upcoming_count": upcoming.count(),
        "today_count": upcoming.filter(date=today).count(),
        "range_days": days,
        "ranges": list(CHART_RANGES),
        "period_total": sum(chart["total"]),
        "period_confirmed": sum(chart["confirmed"]),
        "chart": chart,
    }
