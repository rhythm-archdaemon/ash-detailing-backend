from decimal import Decimal

import pytest

from apps.catalogue.models import Discount
from apps.catalogue.pricing import Discounts, apply_discount, quote
from apps.catalogue.services import set_discount


def test_apply_discount_rounds_half_up():
    assert apply_discount(Decimal("99.99"), Decimal("10")) == Decimal("89.99")
    assert apply_discount(Decimal("10.05"), Decimal("50")) == Decimal("5.03")
    assert apply_discount(Decimal("50"), Decimal("0")) == Decimal("50")


def test_quote_without_discounts(half, suv, pet_hair, shampoo):
    q = quote(half, suv, [pet_hair, shampoo])
    assert (q.service_price, q.addons_price, q.discount_amount, q.total) == (
        Decimal("100"), Decimal("45"), Decimal("0"), Decimal("145"),
    )


def test_quote_applies_best_discount_without_stacking(half, suv):
    set_discount(None, Decimal("10"))  # all services
    set_discount(half, Decimal("25"))  # this service
    q = quote(half, suv, [])
    assert q.service_price == Decimal("75.00")
    assert q.discount_amount == Decimal("25.00")


def test_inactive_discount_is_ignored(half, suv):
    set_discount(half, Decimal("25"), is_active=False)
    assert quote(half, suv, []).service_price == Decimal("100")


def test_addon_discount(half, suv, pet_hair):
    set_discount(pet_hair, Decimal("20"))
    q = quote(half, suv, [pet_hair])
    assert q.addons_price == Decimal("12.00")
    assert q.discount_amount == Decimal("3.00")
    assert q.total == Decimal("112.00")


def test_price_on_request_has_no_total(quoted, suv, pet_hair):
    q = quote(quoted, suv, [pet_hair])
    assert q.service_price is None and q.total is None
    assert q.addons_price == Decimal("15")


def test_quote_refuses_a_vehicle_the_service_isnt_offered_for(full, car):
    with pytest.raises(ValueError):
        quote(full, car, [])


def test_set_discount_none_removes_it(half):
    set_discount(half, Decimal("10"))
    assert Discount.objects.count() == 1
    set_discount(half, None)
    assert Discount.objects.count() == 0
    assert Discounts().for_service(half.pk) == Decimal("0")
