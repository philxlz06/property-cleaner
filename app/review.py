"""The rules for review: what each button says, and which typed values we accept.

Like the pipeline, it never touches the website or the database. An "item" is
anything with a field, kind, level, message and suggested_value.
"""
import math
from datetime import date

from app.clean import clean_address, clean_city, clean_number, clean_state, clean_zip, squish
from app.validate import (
    CHECKED_FIELDS, LIMITS, MONEY, check_home, is_empty, why_impossible,
)

NAMES = {field: name for field, (name, *_) in CHECKED_FIELDS.items()} | {
    "address": "Address", "unit": "Unit", "property_type": "Type", "status": "Status",
    "first_listed_date": "First listed", "listed_date": "Listed date", "source": "Source",
    "home": "Home", "import": "Import", "review": "Review",
}
WITHOUT = {
    "list_price": "a price", "zip": "a ZIP code", "year_built": "a year built",
    "lot_sqft": "a lot size", "arv_estimate": "an ARV estimate",
    "repair_estimate": "a repair estimate", "rent_estimate_monthly": "a rent estimate",
}
IDENTITY = ("unit", "city", "state")  # with the address, these say which home it is
DAYS_LISTED_GAP = 7  # days listed may be off by this much before we mention it


class NotSaved(Exception):
    """A decision we can't save yet. The message is shown to the manager."""

    def __init__(self, message: str, warnings=(), match=None):
        super().__init__(message)
        self.warnings = list(warnings)  # they can tick "I checked, this is right"
        self.match = match              # the other home this one would become


# --- What the manager sees ---

def fields_of(item) -> list[str]:
    return ["list_price", "sqft"] if item.kind == "mismatch" else [item.field]


def show_value(field: str, value) -> str:
    if is_empty(value):
        return ""
    if isinstance(value, date):
        return f"{value:%b} {value.day}, {value.year}"
    if field in LIMITS and field != "year_built":
        return f"${value:,}" if field in MONEY else f"{value:,}"
    return str(value)


def approve_label(item) -> str | None:
    """What the approve button says, or None if there's nothing safe to approve."""
    if item.field == "unit":
        return "Keep as a separate home"
    if item.kind == "mismatch":
        return "Export without price and square footage"
    if item.suggested_value:
        return f"Use {show_value(item.field, suggestion(item))}"
    if item.field in IDENTITY:
        return None  # a home without a city or state is no use to anyone
    return f"Export without {WITHOUT.get(item.field, NAMES[item.field].lower())}"


# --- What a decision changes ---

def suggestion(item):
    text = item.suggested_value
    return clean_number(text) if text and item.field in LIMITS else text


def approved_values(item, home: dict) -> dict:
    if not approve_label(item):
        raise NotSaved("Type a value, or leave this home out.")
    if item.field == "unit":
        return {"unit": home["unit"]}
    return {field: suggestion(item) for field in fields_of(item)}


def both_right_values(item, home: dict) -> dict:
    values = {field: home[field] for field in fields_of(item)}
    if item.kind != "mismatch" or None in values.values():
        raise NotSaved("Type the price and square footage first.")
    return values


def typed_values(item, typed: dict[str, str]) -> dict:
    """The form has one box, "value". Only a mismatch has a second one, "sqft"."""
    if item.kind == "mismatch":
        typed = {"list_price": typed["value"], "sqft": typed["sqft"]}
        # An empty box means "I don't know this one", but one of them must be known.
        values = {f: read_value(f, typed[f]) if squish(typed[f]) else None for f in fields_of(item)}
        if set(values.values()) == {None}:
            raise NotSaved("Type a price, a square footage, or both.")
        return values
    return {item.field: read_value(item.field, typed["value"])}


def read_value(field: str, text: str):
    """Turn typed text into a value, or say why it can't be one."""
    text = squish(text)
    if field == "unit":
        return read_unit(text)
    if not text:
        raise NotSaved("Type a value first.")
    if field in LIMITS:
        value = clean_number(text)
        if value is None or math.isinf(value):
            raise NotSaved(f"“{text}” isn't a number we can read.")
        return value

    value = {"city": clean_city, "state": clean_state, "zip": clean_zip}[field](text)
    # No state is given here, so for a ZIP this only checks that it has 5 digits.
    if reason := why_impossible(field, {field: value}, date.today()):
        raise NotSaved(f"{reason}.")
    return value


def read_unit(text: str) -> str:
    """'apt 4b' -> '4B'. Empty means the home has no unit."""
    if not text:
        return ""
    _, unit = clean_address(f"1 Main St unit {text}")
    if not unit:
        raise NotSaved(f"“{text}” isn't a unit we can read. Try something like 4B.")
    return unit


def find_warnings(home: dict, new: dict) -> list[str]:
    """Why the new values are hard to believe. The manager can still insist."""
    after = {**home, **new}
    check = [field for field in new if field in LIMITS or field == "zip"]
    if "state" in new:
        check.append("zip")
    found = [why_impossible(field, after, date.today()) for field in check]
    if {"list_price", "sqft"} & new.keys():
        found.append(why_mismatched(after))
    return [reason for reason in found if reason]


def why_mismatched(home: dict) -> str | None:
    numbers = {field: home[field] for field in ("list_price", "sqft")}
    return next((p.message for p in check_home(numbers, []) if p.kind == "mismatch"), None)


def also_settled(item, others: list, status: str, after: dict) -> list:
    """Other open items this decision answers, so nobody is asked twice."""
    done = fields_of(item)
    if not {"list_price", "sqft"} & set(done):
        return []
    if status == "edited" or item.kind == "mismatch":
        return [o for o in others if o.field in done or o.kind == "mismatch"]
    if why_mismatched(after) is None:
        return [o for o in others if o.kind == "mismatch"]
    return []


# --- Moving through the queue ---

def next_home(before: list[tuple[int, int]], after: list[tuple[int, int]], home_id: int) -> int | None:
    """Stay on a home until its section is done, then move on.

    Both lists are (home id, place in the queue), in order.
    """
    was, now = dict(before).get(home_id), dict(after).get(home_id)
    if was is None:
        return after[0][0] if after else None
    if now is not None and is_optional(now) == is_optional(was):
        return home_id
    later = [id for id, place in after if (place, id) > (was, home_id)]
    return later[0] if later else (after[0][0] if after else None)


OPTIONAL = 9  # after every home that needs a decision


def is_optional(place: int) -> bool:
    return place == OPTIONAL


# --- Listed dates ---

def compare_days(listed: date | None, days_listed, uploaded: date, today: date) -> dict:
    """Days listed was true when the file was made, so compare it with the upload date."""
    if not listed:
        return {"since": None, "note": ""}
    at_upload = (uploaded - listed).days
    note = ""
    if days_listed is not None and abs(at_upload - days_listed) > DAYS_LISTED_GAP:
        note = f"Doesn't match: {at_upload:,} days had passed when the file was uploaded."
    return {"since": (today - listed).days, "note": note}
