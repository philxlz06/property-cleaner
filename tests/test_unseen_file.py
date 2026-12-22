"""Lessons from data/nasty.csv, written by an AI that never saw our rules.

data/nasty-answers.md explains every trap in it.
"""
from datetime import date
from pathlib import Path

import pytest

from app.clean import clean_date, clean_type
from app.pipeline import level, run
from app.read_csv import read_csv
from app.validate import INCOMPLETE, check_row

FILE = Path(__file__).parent.parent / "data" / "nasty.csv"
TODAY = date(2026, 12, 22)


@pytest.fixture(scope="module")
def result():
    return run(read_csv(FILE.read_bytes()).rows, TODAY)


def find(result, address):
    return [home for home in result.homes if home.values["address"] == address]


@pytest.mark.parametrize("one, other", [
    ("4127 E Larkmoor Ave", "4127 W Larkmoor Ave"),
    ("1406 Fernlock Ct", "1408 Fernlock Ct"),
    ("5521 Marrowind Ave NW", "5521 1/2 Marrowind Ave NW"),
])
def test_lookalike_homes_are_never_combined(result, one, other):
    assert len(find(result, one)) == len(find(result, other)) == 1


def test_same_street_in_two_states_is_two_homes(result):
    assert {h.values["state"] for h in find(result, "210 Oakhollow Ln")} == {"MA", "IL"}


def test_yearly_rent_is_removed_with_a_warning(result):
    [home] = find(result, "2275 S Yarrowby St")
    assert home.values["rent_estimate_monthly"] is None
    assert level(home) == INCOMPLETE


def test_lot_size_in_acres_is_removed_but_zero_is_kept(result):
    [house] = find(result, "4610 Bramsey St")
    [condo] = [h for h in find(result, "1900 Corvane Bay Dr") if h.values["unit"] == "1204"]
    assert house.values["lot_sqft"] is None
    assert condo.values["lot_sqft"] == 0


def test_house_number_with_a_dash_is_a_real_address():
    _, problems = check_row({"address": "84-17 Pellbrook Ave"}, TODAY)
    assert "address" not in [p.field for p in problems]


@pytest.mark.parametrize("messy, expected", [
    ("SFR", "Single Family"), ("house", "Single Family"), ("single-family", "Single Family"),
    ("townhome", "Townhouse"), ("CONDO", "Condo"), ("Multi-Family", "Multi-Family"),
    ("duplex", "Duplex"), ("", ""),
])
def test_property_types_have_one_name(messy, expected):
    assert clean_type(messy) == expected


@pytest.mark.parametrize("messy, expected", [
    ("20260903", date(2026, 9, 3)), ("Nov 2, 2026", date(2026, 11, 2)),
    ("November 2 2026", date(2026, 11, 2)), ("20261399", None), ("Foo 2, 2026", None),
])
def test_more_date_formats(messy, expected):
    assert clean_date(messy, {}) == expected
