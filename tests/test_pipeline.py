"""Runs the whole pipeline, including the real sample file."""
import csv
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from app.pipeline import GOOD, level, run
from app.validate import INCOMPLETE, MUST_DECIDE

DATA = Path(__file__).parent.parent / "data"
TODAY = date(2026, 12, 22)


def load(name):
    with open(DATA / name, newline="") as file:
        return list(csv.DictReader(file))


@pytest.fixture(scope="module")
def sample():
    return run(load("messy-properties.csv"), TODAY)


def find(result, address):
    [home] = [h for h in result.homes if h.values["address"] == address]
    return home


def test_sample_becomes_120_homes(sample):
    assert len(sample.rows) == 187
    assert len(sample.homes) == 120
    assert Counter(level(h) for h in sample.homes) == {GOOD: 68, INCOMPLETE: 39, MUST_DECIDE: 13}


def test_every_row_ends_up_in_exactly_one_place(sample):
    in_homes = [row["record_id"] for home in sample.homes for row in home.rows]
    set_aside = [r.row["record_id"] for r in sample.set_aside]
    assert sorted(in_homes + set_aside) == sorted(r["record_id"] for r in load("messy-properties.csv"))


def test_sample_matches_the_answer_key(sample):
    """properties.csv is the clean version of 30 of these homes. Tests only."""
    text = ["zip", "property_type", "status"]
    numbers = [
        "beds", "baths", "sqft", "year_built", "lot_sqft", "list_price", "arv_estimate",
        "repair_estimate", "rent_estimate_monthly", "days_listed",
    ]
    for answer in load("properties.csv"):
        home = find(sample, answer["address"])
        assert home.values["city"] == answer["city"]
        for name in text:
            assert home.values[name] == answer[name], (answer["address"], name)
        for name in numbers:
            assert home.values[name] == float(answer[name]), (answer["address"], name)


def test_false_price_is_ignored_even_when_it_is_the_newest(sample):
    home = find(sample, "9678 Magnolia Ct")
    assert home.values["list_price"] == 144000
    assert level(home) == GOOD
    [erased] = [c for c in home.changes if c.field == "list_price" and c.old == "1200"]
    assert (erased.record_id, erased.new) == ("R0114", "")


def test_report_shows_before_and_after(sample):
    assert (sample.before["Duplicate rows"], sample.after["Duplicate rows"]) == (67, 0)
    assert (sample.before["Beds: missing"], sample.after["Beds: missing"]) == (20, 12)
    assert (sample.before["Price: conflict"], sample.after["Price: conflict"]) == (3, 3)


def test_source_scores(sample):
    assert sample.sources["Partner Feed"] == (21, 31)
    assert sum(usable for usable, _ in sample.sources.values()) == 106


def test_file_warnings(sample):
    assert len(sample.warnings) == 2


def test_original_rows_are_never_modified():
    rows = load("messy-properties.csv")
    run(rows, TODAY)
    assert rows == load("messy-properties.csv")


def test_row_without_an_address_is_set_aside_not_lost():
    rows = load("messy-properties.csv")[:3]
    rows[0]["address"] = ""
    result = run(rows, TODAY)
    assert [r.raw["record_id"] for r in result.set_aside] == ["R0001"]
    assert len(result.homes) == 2


def test_city_typo_needs_a_person():
    rows = load("messy-properties.csv")
    rows[0]["city"] = "Dalas"
    result = run(rows, TODAY)
    [home] = [h for h in result.homes if h.values["city"] == "Dalas"]
    assert level(home) == MUST_DECIDE
    assert any("Dallas" in p.message for p in home.problems)


def test_huge_number_does_not_stop_the_whole_file():
    rows = load("messy-properties.csv")
    rows[0]["days_listed"] = "99999999999"
    assert len(run(rows, TODAY).homes) == 120


def test_empty_file():
    assert run([], TODAY).homes == []
