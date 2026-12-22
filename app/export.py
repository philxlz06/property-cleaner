"""Turns accepted homes into a CSV file. Homes in, text out."""
import csv
import io
from dataclasses import dataclass
from datetime import date

from app.pipeline import GOOD
from app.validate import INCOMPLETE, MUST_DECIDE, Problem

# Columns copied straight from the home.
VALUE_COLUMNS = [
    "address", "unit", "city", "state", "zip", "property_type", "beds", "baths", "sqft",
    "year_built", "lot_sqft", "list_price", "arv_estimate", "repair_estimate",
    "rent_estimate_monthly", "days_listed", "status", "first_listed_date",
]
COLUMNS = ["id", *VALUE_COLUMNS, "sources", "source_records", "warnings", "needs_review"]
# Left blank until a person decides, so a wrong number never leaves the app.
BLANK_UNTIL_DECIDED = {"list_price", "sqft", "beds", "baths"}


@dataclass
class ExportHome:
    id: int
    level: str
    values: dict
    rows: list[tuple[str, str]]  # (source, record_id) of every row it was built from
    open_problems: list[Problem]


def ready_homes(homes: list[ExportHome]) -> list[ExportHome]:
    return [home for home in homes if home.level in (GOOD, INCOMPLETE)]


def to_csv(homes: list[ExportHome]) -> str:
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow(COLUMNS)
    for home in homes:
        line = to_line(home)
        writer.writerow([to_cell(line[name]) for name in COLUMNS])
    return text.getvalue()


def to_line(home: ExportHome) -> dict:
    blank = undecided_fields(home)
    return {
        "id": f"H{home.id:04d}",
        **{name: None if name in blank else home.values[name] for name in VALUE_COLUMNS},
        "sources": "; ".join(source for source, _ in home.rows),
        "source_records": "; ".join(record_id for _, record_id in home.rows),
        "warnings": messages(home, INCOMPLETE),
        "needs_review": messages(home, MUST_DECIDE),
    }


def undecided_fields(home: ExportHome) -> set[str]:
    problems = [p for p in home.open_problems if p.level == MUST_DECIDE]
    fields = {p.field for p in problems} & BLANK_UNTIL_DECIDED
    # An impossible price is removed when it arrives. If the price is still here,
    # it doesn't add up with the sqft, and either one could be wrong.
    if home.values["list_price"] is not None and any(
        p.field == "list_price" and p.kind == "impossible" for p in problems
    ):
        fields.add("sqft")
    return fields


def messages(home: ExportHome, level: str) -> str:
    # Not "; ", because some messages already use it.
    return " | ".join(p.message for p in home.open_problems if p.level == level)


def to_cell(value) -> str | int | float:
    if value is None:
        return ""
    if isinstance(value, date):
        return value.isoformat()
    # A spreadsheet would run text like =1+1 as a formula. Real numbers are safe.
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value
