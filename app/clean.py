"""Step 1: fix the format of a row without changing what it means.

Nothing here decides if a value is believable. That is validate.py's job.
"""
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from app.states import STATE_NAMES

STREET_WORDS = {
    "street": "St", "avenue": "Ave", "av": "Ave", "lane": "Ln", "drive": "Dr",
    "boulevard": "Blvd", "court": "Ct", "road": "Rd", "place": "Pl",
    "terrace": "Ter", "circle": "Cir", "parkway": "Pkwy", "trail": "Trl",
}
DIRECTIONS = {
    "north": "N", "south": "S", "east": "E", "west": "W",
    "n": "N", "s": "S", "e": "E", "w": "W",
    "ne": "NE", "nw": "NW", "se": "SE", "sw": "SW",
}
# Fixes words, not whole city names, so it also works on cities we haven't seen.
CITY_WORDS = {"ft": "Fort", "mt": "Mount", "cty": "City"}
SOURCES = {
    "county records": "County Records", "partner feed": "Partner Feed",
    "agent spreadsheet": "Agent Spreadsheet", "legacy": "Legacy System",
    "legacy system": "Legacy System", "manual entry": "Manual Entry",
}
PROPERTY_TYPES = {
    "single family": "Single Family", "single family home": "Single Family",
    "sfr": "Single Family", "sfh": "Single Family", "house": "Single Family",
    "townhouse": "Townhouse", "townhome": "Townhouse", "town house": "Townhouse",
    "condo": "Condo", "condominium": "Condo",
    "multi family": "Multi-Family", "multifamily": "Multi-Family",
}
NUMBER_FIELDS = [
    "beds", "baths", "sqft", "year_built", "lot_sqft", "list_price",
    "arv_estimate", "repair_estimate", "rent_estimate_monthly", "days_listed",
]
UNIT = re.compile(r"[\s,]+(?:apartment|apt|unit|suite|ste|#)[\s.#]*([\w-]+)$", re.I)
NUMBER = re.compile(r"^\$?\s*(-?[\d,]*\.?\d+)\.?\s*(?:sq\.?\s*ft\.?|sf)?$", re.I)


@dataclass
class Change:
    """One line of a home's history: what changed, from what, to what, and why."""
    record_id: str  # which row it came from, or "" for the whole home
    field: str
    old: str
    new: str
    reason: str


def squish(text) -> str:
    """Trim the ends and turn repeated spaces into one."""
    return " ".join(str(text or "").split())


def clean_address(text) -> tuple[str, str]:
    """'1238 ASH DRIVE, Apt 4b' -> ('1238 Ash Dr', '4B')"""
    text = squish(text)
    unit = ""
    if match := UNIT.search(text):
        unit = match.group(1).upper()
        text = text[: match.start()]

    words = [w.strip(".,").lower() for w in text.split()]
    words = [w for w in words if w]
    result = [w.capitalize() for w in words]

    # Directions only count next to the number or at the very end, and only in
    # longer addresses, so "100 North St" keeps its street name.
    if len(words) >= 4:
        for i in (1, len(words) - 1):
            result[i] = DIRECTIONS.get(words[i], result[i])

    # Shorten the street type: the last word, or the one before a direction.
    if len(words) >= 3:
        last = len(words) - 1
        if words[last] in DIRECTIONS and len(words) >= 4:
            last -= 1
        result[last] = STREET_WORDS.get(words[last], result[last])

    return " ".join(result), unit


def clean_city(text) -> str:
    words = squish(text).replace(".", "").lower().split()
    return " ".join(CITY_WORDS.get(w, w.capitalize()) for w in words)


def clean_state(text) -> str:
    """'Texas' or 'tx' -> 'TX'. Anything else is left for validate.py to question."""
    text = squish(text).replace(".", "")
    return STATE_NAMES.get(text.lower(), text.upper())


def clean_zip(text) -> str:
    """Drop the +4 part. Short ZIPs are left alone: the missing digit could be
    anywhere, so adding a zero would invent a ZIP."""
    text = squish(text)
    if re.fullmatch(r"\d{5}-?\d{4}", text):
        return text[:5]
    return re.sub(r"\.0$", "", text)


def clean_number(text) -> int | float | None:
    """'$144,000.0' -> 144000. Returns None for anything it can't read."""
    match = NUMBER.match(squish(text))
    if not match:
        return None
    value = float(match.group(1).replace(",", ""))
    return int(value) if value.is_integer() else value


def clean_source(text) -> str:
    name = squish(text).replace("_", " ").lower()
    return SOURCES.get(name, name.title())


def clean_type(text) -> str:
    name = squish(squish(text).replace("-", " ").replace("_", " ")).lower()
    return PROPERTY_TYPES.get(name, squish(text).title())


def learn_date_order(rows) -> dict[tuple[str, str], str]:
    """Work out if 03/04/2026 means March 4 or April 3, using the file itself.

    A date like 25-03-2026 can only be day-first, so it tells us how other dash
    dates were written. Evidence is kept per source, because each source may
    write dates its own way, and also for the whole file (source "").
    Mixed evidence gives no answer.
    """
    evidence = defaultdict(set)
    for row in rows:
        match = re.fullmatch(r"(\d{1,2})([-/])(\d{1,2})\2\d{4}", squish(row.get("listed_date")))
        if match:
            first, separator, second = int(match[1]), match[2], int(match[3])
            if first > 12:
                found = "day first"
            elif second > 12:
                found = "month first"
            else:
                continue
            evidence[clean_source(row.get("source")), separator].add(found)
            evidence["", separator].add(found)
    return {key: found.pop() for key, found in evidence.items() if len(found) == 1}


def clean_date(text, order: dict[tuple[str, str], str], source: str = "") -> date | None:
    """Returns None if the date is unreadable or could mean two different days."""
    text = squish(text)
    try:
        if match := re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", text):
            return date(int(match[1]), int(match[2]), int(match[3]))
        if re.fullmatch(r"\d{8}", text):  # 20260903
            return datetime.strptime(text, "%Y%m%d").date()
        if re.fullmatch(r"[A-Za-z]{3,9}\.? \d{1,2},? \d{4}", text):  # Nov 2, 2026
            month, day, year = text.replace(",", "").replace(".", "").split()
            return datetime.strptime(f"{month[:3]} {day} {year}", "%b %d %Y").date()
        if match := re.fullmatch(r"(\d{1,2})([-/])(\d{1,2})\2(\d{4})", text):
            first, second, year = int(match[1]), int(match[3]), int(match[4])
            if first > 12 or first == second:
                return date(year, second, first)
            if second > 12:
                return date(year, first, second)
            # Ambiguous: ask this source's habit first, then the whole file's.
            habit = order.get((source, match[2])) or order.get(("", match[2]))
            if habit == "day first":
                return date(year, second, first)
            if habit == "month first":
                return date(year, first, second)
    except ValueError:  # a day that doesn't exist, like 2026-02-31
        pass
    return None


def clean_row(raw: dict, date_order: dict[tuple[str, str], str]) -> tuple[dict, list[Change]]:
    """Clean every field in one row and record each change."""
    row, changes = {}, []
    record_id = squish(raw.get("record_id"))

    def save(field, new, reason):
        old = str(raw.get(field) or "")
        row[field] = new
        if old.strip() and new in (None, ""):
            changes.append(Change(record_id, field, old, "", "Could not be read"))
        elif old.strip() and old != str(new):
            changes.append(Change(record_id, field, old, str(new), reason))

    row["record_id"] = record_id
    row["source_id"] = squish(raw.get("id"))  # kept for reference, never matched on

    address, row["unit"] = clean_address(raw.get("address"))
    save("address", address, "Standardized address")
    save("city", clean_city(raw.get("city")), "Standardized city name")
    save("state", clean_state(raw.get("state")), "Standardized state")
    save("zip", clean_zip(raw.get("zip")), "Shortened ZIP to 5 digits")
    save("property_type", clean_type(raw.get("property_type")), "Standardized type")
    save("status", squish(raw.get("status")).title(), "Standardized status")
    save("source", clean_source(raw.get("source")), "Standardized source name")
    for field in NUMBER_FIELDS:
        save(field, clean_number(raw.get(field)), "Removed symbols from number")
    listed_date = clean_date(raw.get("listed_date"), date_order, row["source"])
    save("listed_date", listed_date, "Standardized date")

    return row, changes
