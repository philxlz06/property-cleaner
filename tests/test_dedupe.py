from datetime import date

import pytest

from app.dedupe import find_homes
from app.validate import INCOMPLETE

ROW = {
    "record_id": "R1", "source": "Partner Feed", "address": "100 Oak St", "unit": "",
    "city": "Dallas", "state": "TX", "zip": "75236", "property_type": "Single Family",
    "beds": 3, "baths": 2, "sqft": 1500, "year_built": 1990, "lot_sqft": 5000,
    "list_price": 200000, "arv_estimate": 260000, "repair_estimate": 20000,
    "rent_estimate_monthly": 1800, "days_listed": 10, "status": "Active",
    "listed_date": date(2026, 6, 1),
}


def make_rows(*changes):
    """Copies of ROW numbered R1, R2..., each with its own changes."""
    return [{**ROW, "record_id": f"R{i}", **c} for i, c in enumerate(changes, start=1)]


def questions(homes):
    return [[p.field for p in home.problems] for home in homes]


# --- Are these the same home? ---

def test_same_address_and_city_is_one_home():
    [home] = find_homes(make_rows({}, {}, {}))
    assert [row["record_id"] for row in home.rows] == ["R1", "R2", "R3"]


@pytest.mark.parametrize("change", [
    {"address": "102 Oak St"}, {"address": "100 N Oak St"}, {"city": "Houston"}, {"state": "GA"},
])
def test_different_place_is_a_different_home(change):
    assert len(find_homes(make_rows({}, change))) == 2


def test_matching_details_are_not_enough():
    # The sample has many different addresses with identical beds, sqft and price.
    assert len(find_homes(make_rows({}, {"address": "999 Elm St"}))) == 2


# --- Units. One test per line of the decision table. ---

@pytest.mark.parametrize("kind", ["Single Family", "Duplex", "Townhouse"])
def test_same_unit_is_one_home(kind):
    homes = find_homes(make_rows({"unit": "A", "property_type": kind}, {"unit": "A", "property_type": kind}))
    assert questions(homes) == [[]]


@pytest.mark.parametrize("kind", ["Duplex", "Townhouse"])
def test_different_units_are_different_homes(kind):
    homes = find_homes(make_rows({"unit": "A", "property_type": kind}, {"unit": "B", "property_type": kind}))
    assert questions(homes) == [[], []]


def test_different_units_in_a_single_family_home_need_a_person():
    homes = find_homes(make_rows({"unit": "A"}, {"unit": "B"}))
    assert questions(homes) == [["unit"], ["unit"]]


def test_missing_unit_in_a_single_family_home_is_combined():
    [home] = find_homes(make_rows({"unit": "A"}, {"unit": ""}))
    assert home.values["unit"] == "A"
    assert home.problems == []


@pytest.mark.parametrize("kind", ["Duplex", "Townhouse"])
def test_missing_unit_in_a_shared_building_needs_a_person(kind):
    homes = find_homes(make_rows({"unit": "A", "property_type": kind}, {"unit": "", "property_type": kind}))
    assert questions(homes) == [[], ["unit"]]


# --- Which value wins? ---

def test_gaps_are_filled_from_other_rows():
    [home] = find_homes(make_rows({"beds": None}, {"zip": None}))
    assert (home.values["beds"], home.values["zip"]) == (3, "75236")
    assert home.came_from["beds"] == "R2"


def test_county_wins_on_beds_even_when_older():
    [home] = find_homes(make_rows(
        {"beds": 4, "source": "Partner Feed", "listed_date": date(2026, 12, 1)},
        {"beds": 3, "source": "County Records", "listed_date": date(2026, 1, 1)},
    ))
    assert home.values["beds"] == 3


@pytest.mark.parametrize("name, other", [("beds", 4), ("baths", 3), ("sqft", 2500)])
def test_disagreeing_on_the_house_is_a_warning(name, other):
    [home] = find_homes(make_rows({name: other}, {"source": "County Records"}))
    [problem] = home.problems
    assert (problem.field, problem.level) == (name, INCOMPLETE)
    assert "County Records says" in problem.message


def test_newest_zip_wins_over_county():
    [home] = find_homes(make_rows(
        {"zip": "75201", "listed_date": date(2026, 12, 1)}, {"source": "County Records"},
    ))
    assert home.values["zip"] == "75201"


def test_newest_price_is_suggested_but_a_person_decides():
    [home] = find_homes(make_rows(
        {"list_price": 206000, "source": "County Records", "listed_date": date(2026, 3, 11)},
        {"list_price": 218000, "source": "Partner Feed", "listed_date": date(2026, 12, 4)},
    ))
    assert home.values["list_price"] == 218000
    assert questions([home]) == [["list_price"]]


@pytest.mark.parametrize("other_price, expected", [
    (202000, []),               # exactly 1% apart
    (202001, ["list_price"]),   # just over
])
def test_small_price_gaps_do_not_need_a_person(other_price, expected):
    [home] = find_homes(make_rows({}, {"list_price": other_price}))
    assert questions([home]) == [expected]


def test_first_listed_date_is_the_oldest():
    [home] = find_homes(make_rows(
        {"listed_date": date(2026, 12, 6)}, {"listed_date": date(2026, 5, 3)}, {"listed_date": None},
    ))
    assert home.values["first_listed_date"] == date(2026, 5, 3)


def test_row_without_a_date_never_counts_as_newest():
    [home] = find_homes(make_rows({"status": "New", "listed_date": None}, {"status": "Pending"}))
    assert home.values["status"] == "Pending"


def test_order_of_rows_does_not_change_the_answer():
    rows = make_rows(
        {"list_price": 206000, "listed_date": date(2026, 3, 11)},
        {"list_price": 218000, "listed_date": date(2026, 12, 4), "beds": None},
    )
    [one], [two] = find_homes(rows), find_homes(rows[::-1])
    assert one.values == two.values


def test_history_records_the_value_that_lost():
    [home] = find_homes(make_rows(
        {"beds": 4}, {"beds": 3, "source": "County Records"},
    ))
    [change] = [c for c in home.changes if c.field == "beds"]
    assert (change.record_id, change.old, change.new) == ("R1", "4", "3")
    assert "County" in change.reason
