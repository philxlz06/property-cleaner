"""Step 3: find rows that describe the same home, and combine them into one.

Expects rows that validate.py has already checked, so impossible values are
gone and can't win over real ones.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from app.clean import Change
from app.validate import CHECKED_FIELDS, INCOMPLETE, MONEY, MUST_DECIDE, Problem, is_empty

# Counties keep official building records, so they break ties on facts about the
# house. This is a judgment call: the sample has no case that tests it.
COUNTY = "County Records"
COUNTY_WINS = ["beds", "baths", "sqft", "year_built", "lot_sqft"]
# For everything else, the newest row wins.
NEWEST_WINS = [
    "unit", "zip", "property_type", "status", "list_price", "arv_estimate",
    "repair_estimate", "rent_estimate_monthly", "days_listed",
]
ALLOWED_GAP = 0.01  # values within 1% of each other count as agreeing


@dataclass
class Home:
    values: dict
    rows: list[dict]             # the rows this home was built from
    came_from: dict[str, str]    # column -> record_id of the row we used
    changes: list[Change] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)


def find_homes(rows: list[dict]) -> list[Home]:
    """Group rows by address, city and state, then combine each group."""
    places = defaultdict(list)
    for row in rows:
        places[row["address"], row["city"], row["state"]].append(row)

    homes = []
    for place_rows in places.values():
        for home_rows, question in split_by_unit(place_rows):
            home = combine(home_rows)
            if question:
                home.problems.append(Problem("", "unit", "conflict", MUST_DECIDE, question))
            homes.append(home)
    return homes


def split_by_unit(rows: list[dict]) -> list[tuple[list[dict], str | None]]:
    """Decide which rows at one address are the same home.

    Returns groups of rows, each with a question for a person if we aren't sure.
    When unsure we keep homes apart: an extra home is easy to spot and remove,
    but a wrongly combined one disappears without anyone noticing.
    """
    by_unit = defaultdict(list)
    for row in rows:
        by_unit[row["unit"]].append(row)

    units = sorted(unit for unit in by_unit if unit)
    is_house = {row["property_type"] for row in rows} == {"Single Family"}

    if len(by_unit) == 1:                 # every row agrees, or none has a unit
        return [(rows, None)]
    if is_house and len(units) == 1:      # one home, some rows left the unit out
        return [(rows, None)]

    groups = []
    for unit, group in by_unit.items():
        question = None
        if is_house:
            question = f"Listed as a single family home, but rows mention units {', '.join(units)}"
        elif not unit:
            question = f"No unit number, but other rows here say unit {', '.join(units)}. Same home?"
        groups.append((group, question))
    return groups


def combine(rows: list[dict]) -> Home:
    """Build one home from its rows, recording where every value came from."""
    newest_first = sorted(rows, key=lambda r: r["listed_date"] or date.min, reverse=True)
    county_first = sorted(newest_first, key=lambda r: r["source"] != COUNTY)

    first = rows[0]
    home = Home(
        values={name: first[name] for name in ("address", "city", "state")},
        rows=rows,
        came_from={},
    )
    if len(rows) > 1:
        ids = ", ".join(row["record_id"] for row in rows)
        home.changes.append(Change(
            "", "home", f"{len(rows)} rows", "1 home", f"Same address, city and state: {ids}",
        ))

    for name in COUNTY_WINS:
        pick_value(home, name, county_first, "County wins on facts about the house")
    for name in NEWEST_WINS:
        pick_value(home, name, newest_first, "Newest row wins")

    dates = [row["listed_date"] for row in rows if row["listed_date"]]
    home.values["first_listed_date"] = min(dates, default=None)

    check_conflict(home, "list_price", newest_first, MUST_DECIDE, "the newest price")
    for name in ("beds", "baths", "sqft"):
        check_conflict(home, name, county_first, INCOMPLETE, "county first, then newest")
    return home


def pick_value(home: Home, name: str, rows: list[dict], rule: str) -> None:
    """Use the first row that has a value. The order of rows decides who wins."""
    filled = [row for row in rows if not is_empty(row[name])]
    if not filled:
        home.values[name] = None
        return

    winner = filled[0]
    value = winner[name]
    home.values[name] = value
    home.came_from[name] = winner["record_id"]

    for row in filled[1:]:
        if row[name] != value:
            home.changes.append(Change(
                row["record_id"], name, str(row[name]), str(value),
                f"{rule}: used {winner['source']} ({winner['record_id']})",
            ))
    if len(filled) < len(rows):
        home.changes.append(Change(
            winner["record_id"], name, "", str(value),
            f"Filled a gap using {winner['source']} ({winner['record_id']})",
        ))


def check_conflict(home: Home, name: str, rows: list[dict], level: str, why: str) -> None:
    """Tell a person when sources disagree by more than ALLOWED_GAP."""
    filled = [row for row in rows if not is_empty(row[name])]
    values = [row[name] for row in filled]
    if len(values) < 2 or max(values) - min(values) <= ALLOWED_GAP * min(values):
        return

    def show(row):
        return f"${row[name]:,}" if name in MONEY else f"{row[name]:,}"

    label = CHECKED_FIELDS[name][0].lower()
    said = "; ".join(f"{row['source']} says {show(row)}" for row in filled)
    message = f"Sources disagree on {label}. {said}. Suggested: {show(filled[0])} from {filled[0]['source']} ({why})"
    home.problems.append(Problem("", name, "conflict", level, message))
