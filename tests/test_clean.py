from datetime import date

import pytest

from app.clean import (
    clean_address, clean_city, clean_date, clean_number, clean_row,
    clean_source, clean_state, clean_zip, learn_date_order,
)


@pytest.mark.parametrize("messy, expected", [
    ("1238 ASH DRIVE", ("1238 Ash Dr", "")),
    ("  1238  Ash Dr. ", ("1238 Ash Dr", "")),
    ("100 Oak St, Unit A", ("100 Oak St", "A")),
    ("100 Oak Street Apt 4b", ("100 Oak St", "4B")),
    ("100 Oak St #12", ("100 Oak St", "12")),
    ("55 north main street", ("55 N Main St", "")),
    ("100 North St", ("100 North St", "")),
    ("9 Court St", ("9 Court St", "")),
    ("", ("", "")),
])
def test_address(messy, expected):
    assert clean_address(messy) == expected


def test_different_directions_stay_different():
    assert clean_address("55 N Main St") != clean_address("55 S Main St")


@pytest.mark.parametrize("messy, expected", [
    ("ATLANTA", "Atlanta"),
    ("Fort Worth ", "Fort Worth"),
    ("Ft Worth", "Fort Worth"),
    ("Ft. Worth", "Fort Worth"),
    ("Kansas Cty", "Kansas City"),
])
def test_city(messy, expected):
    assert clean_city(messy) == expected


@pytest.mark.parametrize("messy, expected", [
    ("75236", "75236"),
    ("75236-9363", "75236"),
    ("3035", "3035"),  # never padded to 03035
    ("", ""),
])
def test_zip(messy, expected):
    assert clean_zip(messy) == expected


@pytest.mark.parametrize("messy, expected", [
    ("$144,000.0", 144000),
    ("2,630 sqft", 2630),
    ("1.5", 1.5),
    ("12", 12),  # strange, but readable. validate.py deals with it
    ("", None),
    ("N/A", None),
    ("2 or 3", None),  # must not become 23
])
def test_number(messy, expected):
    assert clean_number(messy) == expected


@pytest.mark.parametrize("messy, expected", [
    ("Texas", "TX"), ("tx", "TX"), ("T.X.", "TX"), ("new  jersey", "NJ"), ("XX", "XX"), ("", ""),
])
def test_state(messy, expected):
    assert clean_state(messy) == expected


def test_source_names():
    assert clean_source("county_records") == "County Records"
    assert clean_source("LEGACY") == "Legacy System"


def dated(*values, source="LEGACY"):
    return [{"listed_date": v, "source": source} for v in values]


def test_date_order_is_learned_from_the_file():
    order = learn_date_order(dated("25-03-2026", "3/25/2026", "2026-01-01"))
    assert clean_date("04-03-2026", order) == date(2026, 3, 4)
    assert clean_date("4/3/2026", order) == date(2026, 4, 3)


def test_each_source_can_write_dates_its_own_way():
    order = learn_date_order(
        dated("25/03/2026", source="LEGACY") + dated("3/25/2026", source="county_records")
    )
    assert clean_date("04/03/2026", order, "Legacy System") == date(2026, 3, 4)
    assert clean_date("04/03/2026", order, "County Records") == date(2026, 4, 3)
    # A source with no evidence of its own can't lean on a file that disagrees.
    assert clean_date("04/03/2026", order, "Partner Feed") is None


def test_source_without_evidence_uses_the_whole_file():
    order = learn_date_order(dated("25-03-2026", source="LEGACY"))
    assert clean_date("04-03-2026", order, "Partner Feed") == date(2026, 3, 4)


def test_unclear_dates_are_not_guessed():
    mixed = learn_date_order(dated("25/03/2026", "3/25/2026"))
    assert mixed == {}
    assert clean_date("04/03/2026", mixed, "Legacy System") is None
    assert clean_date("2026-02-31", {}) is None


def test_row_records_what_changed():
    raw = {"record_id": "R0005", "address": "9678 Magnolia Ct", "city": "atlanta", "list_price": "$144,000.0"}
    row, changes = clean_row(raw, {})
    assert row["city"] == "Atlanta"
    assert row["list_price"] == 144000
    assert [(c.record_id, c.field, c.old, c.new) for c in changes] == [
        ("R0005", "city", "atlanta", "Atlanta"),
        ("R0005", "list_price", "$144,000.0", "144000"),
    ]


def test_cell_with_only_spaces_is_blank_not_a_change():
    row, changes = clean_row({"record_id": "R1", "beds": "   ", "listed_date": " "}, {})
    assert row["beds"] is None
    assert changes == []
