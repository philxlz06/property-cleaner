"""The review rules on their own, without the website or a database."""
from datetime import date
from types import SimpleNamespace

import pytest

from app.review import (
    NotSaved, approve_label, compare_days, find_warnings, next_home, read_value,
)

HOME = {"state": "TX", "zip": "75201", "list_price": 200000, "sqft": 1500}


def item(field, kind="missing", suggested=None):
    return SimpleNamespace(field=field, kind=kind, suggested_value=suggested)


@pytest.mark.parametrize("question, label", [
    (item("list_price", "conflict", "322000"), "Use $322,000"),
    (item("list_price", "impossible"), "Export without a price"),
    (item("list_price", "mismatch"), "Export without price and square footage"),
    (item("baths"), "Export without baths"),
    (item("zip"), "Export without a ZIP code"),
    (item("city", "typo", "Dallas"), "Use Dallas"),
    (item("unit", "conflict"), "Keep as a separate home"),
    (item("city"), None),
    (item("state", "impossible"), None),
])
def test_the_approve_button_says_what_it_does(question, label):
    assert approve_label(question) == label


@pytest.mark.parametrize("field, text, value", [
    ("list_price", " $322,000 ", 322000), ("baths", "1.5", 1.5), ("beds", "4.0", 4),
    ("state", "texas", "TX"), ("city", "ft worth", "Fort Worth"), ("zip", "75201-1234", "75201"),
    ("unit", "apt 4b", "4B"), ("unit", "#12", "12"), ("unit", "4b", "4B"), ("unit", "", ""),
])
def test_typed_values_are_cleaned(field, text, value):
    assert read_value(field, text) == value


@pytest.mark.parametrize("field, text", [
    ("list_price", "cheap"), ("beds", ""), ("beds", "9" * 400), ("state", "ZZ"), ("zip", "7520"),
    ("city", "  "), ("unit", "4 B 7"),
])
def test_values_that_can_never_be_right_are_refused(field, text):
    with pytest.raises(NotSaved):
        read_value(field, text)


def test_warnings():
    assert find_warnings(HOME, {"list_price": 210000}) == []
    assert "too low" in find_warnings(HOME, {"list_price": 12})[0]
    # Fine on its own, but not for this much space.
    assert "doesn't add up" in find_warnings(HOME, {"list_price": 14400})[0]
    assert find_warnings(HOME, {"state": "GA"}) == ["ZIP code 75201 is not in GA"]
    assert find_warnings(HOME, {"list_price": None}) == []


def test_next_home():
    order = [(5, 0), (7, 0), (2, 1), (1, 9), (3, 9)]
    without = lambda home: [pair for pair in order if pair[0] != home]
    assert next_home(order, without(5), 5) == 7
    assert next_home(order, order, 5) == 5                    # still has something to decide
    assert next_home(order, [*without(2), (2, 9)], 2) == 1    # only optional items left
    assert next_home(order, without(3), 3) == 5               # back to the top
    assert next_home([(5, 0)], [], 5) is None


def test_days_listed_is_compared_with_the_upload_date():
    listed, uploaded, today = date(2026, 5, 1), date(2026, 5, 11), date(2026, 6, 10)
    assert compare_days(listed, 10, uploaded, today) == {"since": 40, "note": ""}
    assert compare_days(listed, 17, uploaded, today)["note"] == ""
    assert "10 days had passed" in compare_days(listed, 18, uploaded, today)["note"]
    assert compare_days(None, 18, uploaded, today) == {"since": None, "note": ""}
