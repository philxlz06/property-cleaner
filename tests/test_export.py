import csv
import io
from datetime import date

import pytest

from app.export import COLUMNS, VALUE_COLUMNS, ExportHome, ready_homes, to_csv
from app.validate import Problem


def make_home(*problems, level="good", rows=(("Legacy System", "R1"),), **values):
    blank = dict.fromkeys(VALUE_COLUMNS)
    known = {"address": "1 Oak St", "beds": 3, "baths": 1.5, "sqft": 1500, "list_price": 200000}
    return ExportHome(6, level, {**blank, **known, **values}, list(rows), list(problems))


def read(*homes):
    return list(csv.DictReader(io.StringIO(to_csv(list(homes)))))


def must_decide(field, kind="conflict", message="Please check"):
    return Problem("", field, kind, "must decide", message)


def test_columns_are_in_the_agreed_order():
    assert to_csv([]).strip() == (
        "id,address,unit,city,state,zip,property_type,beds,baths,sqft,year_built,lot_sqft,"
        "list_price,arv_estimate,repair_estimate,rent_estimate_monthly,days_listed,status,"
        "first_listed_date,sources,source_records,warnings,needs_review"
    )
    assert len(COLUMNS) == 23


def test_values_are_written_plainly():
    [line] = read(make_home(
        zip="02134", first_listed_date=date(2026, 5, 3),
        rows=[("Legacy System", "R1"), ("County Records", "R9")],
    ))
    assert line["id"] == "H0006"
    assert (line["beds"], line["baths"], line["zip"]) == ("3", "1.5", "02134")
    assert line["first_listed_date"] == "2026-05-03"
    assert line["unit"] == ""
    assert line["sources"] == "Legacy System; County Records"
    assert line["source_records"] == "R1; R9"


@pytest.mark.parametrize("field", ["list_price", "sqft", "beds", "baths"])
def test_undecided_numbers_are_blank_with_the_reason(field):
    [line] = read(make_home(must_decide(field)))
    assert line[field] == ""
    assert line["needs_review"] == "Please check"
    assert [name for name in ("list_price", "sqft", "beds", "baths") if not line[name]] == [field]


def test_price_and_sqft_are_both_blank_when_they_do_not_add_up():
    [line] = read(make_home(must_decide("list_price", "mismatch"), sqft=9500))
    assert (line["list_price"], line["sqft"]) == ("", "")


def test_sqft_is_kept_when_only_the_price_was_impossible():
    [line] = read(make_home(must_decide("list_price", "impossible"), list_price=None))
    assert (line["list_price"], line["sqft"]) == ("", "1500")
    # Also after a manager fixed the price and then reopened the question.
    [line] = read(make_home(must_decide("list_price", "impossible")))
    assert (line["list_price"], line["sqft"]) == ("", "1500")


def test_a_smaller_disagreement_keeps_the_value_and_warns():
    [line] = read(make_home(Problem("", "beds", "conflict", "incomplete", "3 or 4 beds?")))
    assert (line["beds"], line["warnings"], line["needs_review"]) == ("3", "3 or 4 beds?", "")


def test_a_city_question_keeps_the_city():
    [line] = read(make_home(must_decide("city", "typo"), city="Dalas"))
    assert (line["city"], line["needs_review"]) == ("Dalas", "Please check")


@pytest.mark.parametrize("start", ["=", "+", "-", "@"])
def test_text_cannot_run_as_a_formula(start):
    [line] = read(make_home(city=f"{start}1+1", rows=[(f"{start}x", f"{start}y")]))
    assert line["city"] == f"'{start}1+1"
    assert (line["sources"], line["source_records"]) == (f"'{start}x", f"'{start}y")


def test_ready_homes_leaves_out_undecided_ones():
    homes = [make_home(level=level) for level in ("good", "incomplete", "must decide")]
    assert [home.level for home in ready_homes(homes)] == ["good", "incomplete"]
