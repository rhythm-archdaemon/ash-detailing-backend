import calendar
from datetime import date

from django.utils import timezone

from apps.catalogue.models import MembershipPlan

from .models import Membership

Status = Membership.Status


class MembershipError(Exception):
    def __init__(self, message, code="invalid"):
        super().__init__(message)
        self.message = message
        self.code = code


def add_period(day, billing_period):
    months = 12 if billing_period == MembershipPlan.Period.YEARLY else 1
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def request_membership(user, plan):
    """A member asks to join a plan. Staff activate it once the first payment is in."""
    if user.account_type != user.AccountType.MEMBER:
        raise MembershipError("Only member accounts can join a plan.", "not_member")
    if not plan.is_active:
        raise MembershipError("That plan is no longer available.", "plan_inactive")

    current = getattr(user, "membership", None)
    if current is None:
        return Membership.objects.create(user=user, plan=plan)
    if current.status == Status.PENDING:
        raise MembershipError("Your membership request is waiting for approval.", "already_requested")
    if current.in_force():
        raise MembershipError(
            f"Your current membership runs until {current.current_period_end:%d %b %Y}.", "already_member"
        )
    current.plan, current.status = plan, Status.PENDING  # lapsed or cancelled: start over
    current.started_at = current.current_period_end = current.cancelled_at = None
    current.save()
    return current


def activate_membership(membership):
    if membership.status != Status.PENDING:
        raise MembershipError("Only requests awaiting payment can be activated.", "wrong_status")
    today = timezone.localdate()
    membership.status = Status.ACTIVE
    membership.started_at = today
    membership.current_period_end = add_period(today, membership.plan.billing_period)
    membership.cancelled_at = None
    membership.save()
    return membership


def renew_membership(membership):
    """Record a payment: extend the paid period by one billing period."""
    if membership.status != Status.ACTIVE:
        raise MembershipError("Only active memberships can be renewed.", "wrong_status")
    today = timezone.localdate()
    start = max(today, membership.current_period_end or today)
    membership.current_period_end = add_period(start, membership.plan.billing_period)
    membership.save()
    return membership


def cancel_membership(membership):
    if membership.status == Status.CANCELLED:
        raise MembershipError("This membership is already cancelled.", "wrong_status")
    never_started = membership.started_at is None
    membership.status = Status.CANCELLED
    membership.cancelled_at = timezone.now()
    if never_started:
        membership.current_period_end = None  # nothing was paid for, so no benefits to keep
    membership.save()
    return membership