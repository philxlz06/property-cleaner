"""Step 2: decide which values we believe.

Missing means we don't know. Impossible means we were told something false,
which is worse, because someone might believe it.
"""
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from difflib import get_close_matches

from app.states import STATE_ZIPS, zip_is_in_state

# How serious a problem is, worst first.
SET_ASIDE = "set aside"      # can't tell which home this is
MUST_DECIDE = "must decide"  # held back from export until a person decides
INCOMPLETE = "incomplete"    # exported, with a warning

# Lowest and highest value we believe. Real prices in the sample run from
# $94k to $428k and sqft from 872 to 3,165, so these are deliberately loose.
LIMITS = {
    "list_price": (10_000, 5_000_000),
    "sqft": (300, 10_000),
    "beds": (0, 15),
    "baths": (0.5, 15),
    "year_built": (1800, 2030),
    "lot_sqft": (0, 50_000_000),
    "days_listed": (0, 3_650),
    "arv_estimate": (10_000, 10_000_000),
    "repair_estimate": (0, 2_000_000),
    "rent_estimate_monthly": (100, 50_000),
}
MONEY = {"list_price", "arv_estimate", "repair_estimate", "rent_estimate_monthly"}
PRICE_PER_SQFT = (20, 1_500)
MAX_RENT_SHARE = 0.05  # monthly rent above 5% of the price is probably a yearly figure
SMALLEST_LOT = 100     # sqft. 0 is fine (condos), but 0.25 is probably acres

# field: (name people see, level if missing, level if impossible)
CHECKED_FIELDS = {
    "city": ("City", MUST_DECIDE, MUST_DECIDE),
    "state": ("State", MUST_DECIDE, MUST_DECIDE),
    "list_price": ("Price", MUST_DECIDE, MUST_DECIDE),
    "sqft": ("Square footage", INCOMPLETE, MUST_DECIDE),
    "beds": ("Beds", INCOMPLETE, MUST_DECIDE),
    "baths": ("Baths", INCOMPLETE, MUST_DECIDE),
    "zip": ("ZIP code", INCOMPLETE, INCOMPLETE),
    "year_built": ("Year built", INCOMPLETE, INCOMPLETE),
    "lot_sqft": ("Lot size", INCOMPLETE, INCOMPLETE),
    "days_listed": ("Days listed", INCOMPLETE, INCOMPLETE),
    # Estimates are opinions, not facts, so a bad one never blocks a home.
    "arv_estimate": ("ARV estimate", INCOMPLETE, INCOMPLETE),
    "repair_estimate": ("Repair estimate", INCOMPLETE, INCOMPLETE),
    "rent_estimate_monthly": ("Rent estimate", INCOMPLETE, INCOMPLETE),
}


@dataclass
class Problem:
    record_id: str  # which row it came from, or "" for the whole home
    field: str
    kind: str     # "missing", "impossible", "conflict" or "mismatch"
    level: str    # SET_ASIDE, MUST_DECIDE or INCOMPLETE
    message: str  # plain words, shown to the manager


def is_empty(value) -> bool:
    return value is None or value == ""  # 0 beds is a real answer, not empty


def fits_sqft(price, sqft) -> bool:
    low, high = PRICE_PER_SQFT
    return low <= price / sqft <= high


def is_believable_price(price, sqft) -> bool:
    """Can we judge other values against this price?"""
    low, high = LIMITS["list_price"]
    if is_empty(price) or not low <= price <= high:
        return False
    return not sqft or fits_sqft(price, sqft)


def why_impossible(field: str, row: dict, today: date) -> str | None:
    """Say why this value can't be true, or return None if it could be."""
    value = row.get(field)
    if is_empty(value):
        return None

    if field == "lot_sqft" and 0 < value < SMALLEST_LOT:
        return f"Lot size of {value:,} sqft is too small. It may be in acres"

    # A wrong price would make a good rent look wrong, so a doubtful price proves nothing.
    if field == "rent_estimate_monthly" and is_believable_price(row.get("list_price"), row.get("sqft")):
        price = row["list_price"]
        if value > price * MAX_RENT_SHARE:
            return f"Rent estimate of ${value:,} a month is too high for a ${price:,} home"

    if field in LIMITS:
        low, high = LIMITS[field]
        if low <= value <= high:
            return None
        size = "low" if value < low else "high"
        shown = str(value) if field == "year_built" else f"{value:,}"
        shown = f"${shown}" if field in MONEY else shown
        return f"{CHECKED_FIELDS[field][0]} of {shown} is too {size} to be real"

    if field == "zip":
        if not re.fullmatch(r"\d{5}", value):
            return f"ZIP code {value} doesn't have 5 digits"
        state = row.get("state")
        if state in STATE_ZIPS and not zip_is_in_state(value, state):
            return f"ZIP code {value} is not in {state}"

    if field == "state" and value not in STATE_ZIPS:
        return f"{value} is not a US state code"

    if field == "listed_date" and value > today:
        return f"Listed date {value} is in the future"

    return None


def check_row(row: dict, today: date) -> tuple[dict, list[Problem]]:
    """Return a copy of the row without impossible values, plus every problem."""
    row, problems = dict(row), []
    record_id = row.get("record_id", "")

    if not re.match(r"\d[\w/-]* \w", row.get("address") or ""):
        message = "No street address, so we can't tell which home this is"
        problems.append(Problem(record_id, "address", "missing", SET_ASIDE, message))

    for field, (name, if_missing, if_impossible) in CHECKED_FIELDS.items():
        if is_empty(row.get(field)):
            problems.append(Problem(record_id, field, "missing", if_missing, f"{name} is missing"))
        elif reason := why_impossible(field, row, today):
            problems.append(Problem(record_id, field, "impossible", if_impossible, reason))
            row[field] = None

    if reason := why_impossible("listed_date", row, today):
        problems.append(Problem(record_id, "listed_date", "impossible", INCOMPLETE, reason))
        row["listed_date"] = None

    return row, problems


def check_home(home: dict, row_problems: list[Problem]) -> list[Problem]:
    """What is still wrong after a home's rows have filled each other's gaps?"""
    problems = []
    for field in CHECKED_FIELDS:
        if is_empty(home.get(field)):
            found = [p for p in row_problems if p.field == field]
            # A false value is worse than a blank, so report that one first.
            found.sort(key=lambda p: p.kind != "impossible")
            problems += found[:1]

    price, sqft = home.get("list_price"), home.get("sqft")
    if price and sqft and not fits_sqft(price, sqft):
        message = f"${price:,} for {sqft:,} sqft doesn't add up. One of them is probably wrong"
        problems.append(Problem("", "list_price", "mismatch", MUST_DECIDE, message))
    return problems


def suggest_city(city: str, counts: Counter) -> str | None:
    """'Huston' -> 'Houston' if Houston is common in the file and Huston is rare."""
    if not city or counts[city] > 2:
        return None
    common = [name for name, n in counts.items() if n >= 3]
    matches = get_close_matches(city, common, n=1, cutoff=0.85)
    return matches[0] if matches else None
