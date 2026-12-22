from collections import Counter
from datetime import date

import pytest

from app.states import STATE_NAMES, STATE_ZIPS
from app.validate import (
    INCOMPLETE, MUST_DECIDE, SET_ASIDE, check_home, check_row, suggest_city,
)

TODAY = date(2026, 12, 22)
GOOD = {
    "address": "9678 Magnolia Ct", "city": "Atlanta", "state": "GA", "zip": "30361",
    "beds": 4, "baths": 2, "sqft": 2470, "list_price": 144000,
    "listed_date": date(2026, 4, 25), "year_built": 2013, "arv_estimate": 213000,
    "repair_estimate": 27000, "rent_estimate_monthly": 1850, "lot_sqft": 7593,
    "days_listed": 18,
}


def problems_for(**changes):
    row, problems = check_row({**GOOD, **changes}, TODAY)
    return row, [(p.field, p.kind, p.level) for p in problems]


def test_good_row_has_no_problems():
    assert problems_for() == (GOOD, [])


@pytest.mark.parametrize("field, value", [
    ("list_price", 12), ("list_price", 1200), ("list_price", 9999999),
    ("sqft", 120), ("sqft", 45000), ("beds", 99), ("list_price", -144000),
])
def test_impossible_values_are_removed_and_need_a_decision(field, value):
    row, found = problems_for(**{field: value})
    assert row[field] is None
    assert found == [(field, "impossible", MUST_DECIDE)]


@pytest.mark.parametrize("price", [10_000, 5_000_000])
def test_prices_exactly_on_the_limit_are_believed(price):
    assert problems_for(list_price=price, rent_estimate_monthly=400)[1] == []


@pytest.mark.parametrize("field, empty", [("beds", None), ("baths", None), ("zip", ""), ("sqft", None)])
def test_missing_details_are_only_incomplete(field, empty):
    assert problems_for(**{field: empty})[1] == [(field, "missing", INCOMPLETE)]


@pytest.mark.parametrize("field, value", [
    ("arv_estimate", 12), ("rent_estimate_monthly", 185000), ("year_built", 19650),
    ("days_listed", 99999999999), ("days_listed", -5), ("lot_sqft", 10**12),
])
def test_bad_estimates_are_removed_but_never_block_a_home(field, value):
    row, found = problems_for(**{field: value})
    assert row[field] is None
    assert found == [(field, "impossible", INCOMPLETE)]


def test_zero_repairs_is_a_real_answer():
    assert problems_for(repair_estimate=0)[1] == []


def test_missing_price_needs_a_decision():
    assert problems_for(list_price=None)[1] == [("list_price", "missing", MUST_DECIDE)]


def test_zero_beds_is_a_studio_not_a_missing_value():
    assert problems_for(beds=0)[1] == []


@pytest.mark.parametrize("zip_code", ["3035", "75236"])  # too short, and a Texas ZIP
def test_bad_zip(zip_code):
    assert problems_for(zip=zip_code)[1] == [("zip", "impossible", INCOMPLETE)]


@pytest.mark.parametrize("state, zip_code", [
    ("NJ", "07621"), ("MA", "02108"), ("TX", "73301"), ("CA", "90210"),
])
def test_zip_matches_its_state(state, zip_code):
    assert problems_for(state=state, zip=zip_code)[1] == []


def test_unknown_state_needs_a_decision():
    assert problems_for(state="XX")[1] == [("state", "impossible", MUST_DECIDE)]


def test_every_state_is_covered():
    assert len(STATE_ZIPS) == 52  # 50 states, DC and Puerto Rico
    assert set(STATE_NAMES.values()) == set(STATE_ZIPS)


@pytest.mark.parametrize("address", ["", "Magnolia Ct"])
def test_row_without_a_street_address_is_set_aside(address):
    assert problems_for(address=address)[1] == [("address", "missing", SET_ASIDE)]


def test_problem_says_which_row_it_came_from():
    _, [problem] = check_row({**GOOD, "record_id": "R0079", "sqft": 45000}, TODAY)
    assert problem.record_id == "R0079"


def test_future_date_is_removed():
    row, found = problems_for(listed_date=date(2026, 12, 26))
    assert row["listed_date"] is None
    assert found == [("listed_date", "impossible", INCOMPLETE)]


def test_problem_disappears_when_another_row_filled_the_gap():
    _, problems = check_row({**GOOD, "list_price": 1200}, TODAY)
    assert check_home(GOOD, problems) == []
    assert check_home({**GOOD, "list_price": None}, problems) == problems


def test_price_and_sqft_that_do_not_fit_together():
    # $14,400 passes the price limit, but not for a 2,470 sqft house.
    [problem] = check_home({**GOOD, "list_price": 14400}, [])
    assert (problem.kind, problem.level) == ("mismatch", MUST_DECIDE)


def test_city_typos_are_suggested_not_fixed():
    counts = Counter({"Houston": 30, "Huston": 1, "Dallas": 10, "Austin": 1})
    assert suggest_city("Huston", counts) == "Houston"
    assert suggest_city("Austin", counts) is None
    assert suggest_city("Houston", counts) is None
