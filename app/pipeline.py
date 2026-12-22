"""Runs the three steps in order: clean, validate, dedupe.

This is the only file that knows about all of them. It takes plain rows and
returns plain results, and never touches the website or the database.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from app.clean import Change, clean_row, learn_date_order
from app.dedupe import Home, find_homes
from app.validate import (
    CHECKED_FIELDS, INCOMPLETE, MUST_DECIDE, SET_ASIDE, Problem, check_home, check_row,
    suggest_city,
)

GOOD = "good"


@dataclass
class RowResult:
    """One line of the file: what it said, what we believe, and why."""
    raw: dict
    row: dict
    changes: list[Change]
    problems: list[Problem]


@dataclass
class Result:
    rows: list[RowResult]
    homes: list[Home]
    set_aside: list[RowResult]
    fixed: Counter                       # what was fixed automatically
    before: Counter                      # problems in the file as it arrived
    after: Counter                       # problems still open
    sources: dict[str, tuple[int, int]]  # source -> (usable rows, all rows)
    warnings: list[str]                  # odd things about the file as a whole


def run(raw_rows: list[dict], today: date) -> Result:
    """Every row needs its own record_id, because history is tracked by it."""
    date_order = learn_date_order(raw_rows)
    results = [process_row(raw, date_order, today) for raw in raw_rows]
    by_id = {result.row["record_id"]: result for result in results}

    set_aside = [r for r in results if any(p.level == SET_ASIDE for p in r.problems)]
    usable = [r.row for r in results if r not in set_aside]

    homes = find_homes(usable)
    city_counts = Counter(row["city"] for row in usable)
    for home in homes:
        members = [by_id[row["record_id"]] for row in home.rows]
        home.changes = [c for m in members for c in m.changes] + home.changes
        home.problems += check_home(home.values, [p for m in members for p in m.problems])
        if better := suggest_city(home.values["city"], city_counts):
            message = f"{home.values['city']} looks like a typo. Did they mean {better}?"
            home.problems.append(Problem("", "city", "typo", MUST_DECIDE, message))

    after = Counter(describe(p) for home in homes for p in home.problems)
    before = Counter(describe(p) for r in results for p in r.problems)
    before["Duplicate rows"] = len(usable) - len(homes)
    # Disagreements only show up once rows are side by side, so add them here.
    before += Counter({k: n for k, n in after.items() if k not in before})

    return Result(
        rows=results, homes=homes, set_aside=set_aside,
        fixed=Counter(c.reason for r in results for c in r.changes if c.new),
        before=before, after=after,
        sources=score_sources(results),
        warnings=file_warnings(results, homes),
    )


def process_row(raw: dict, date_order: dict, today: date) -> RowResult:
    """Clean one row, then check it. Erased values go in the history too."""
    cleaned, changes = clean_row(raw, date_order)
    row, problems = check_row(cleaned, today)
    for p in problems:
        if p.kind == "impossible":
            changes.append(Change(p.record_id, p.field, str(cleaned[p.field]), "", f"Ignored: {p.message}"))
    return RowResult(raw, row, changes, problems)


def level(home: Home) -> str:
    """The worst problem decides where a home goes."""
    levels = {p.level for p in home.problems}
    if MUST_DECIDE in levels:
        return MUST_DECIDE
    return INCOMPLETE if INCOMPLETE in levels else GOOD


def describe(problem: Problem) -> str:
    """The name of this type of problem in the report, like 'Price: impossible'."""
    names = {"address": "Address", "unit": "Unit", "listed_date": "Listed date"}
    name = names.get(problem.field) or CHECKED_FIELDS[problem.field][0]
    return f"{name}: {problem.kind}"


def score_sources(results: list[RowResult]) -> dict[str, tuple[int, int]]:
    """How many of each source's rows arrived with nothing missing or impossible?"""
    scores = defaultdict(lambda: (0, 0))
    for result in results:
        usable, total = scores[result.row["source"]]
        has_problem = any(p.field != "listed_date" for p in result.problems)
        scores[result.row["source"]] = (usable + (not has_problem), total + 1)
    return dict(scores)


def file_warnings(results: list[RowResult], homes: list[Home]) -> list[str]:
    """Things worth knowing that would flood the review queue if asked per home."""
    warnings = []

    # Listed date + days listed should land on the day the file was made.
    made_on = Counter(
        r.row["listed_date"] + timedelta(days=r.row["days_listed"])
        for r in results if r.row["listed_date"] and r.row["days_listed"] is not None
    )
    total = made_on.total()
    if total and (agree := max(made_on.values())) < total / 2:
        warnings.append(
            f"Listed date and days listed don't agree on {total - agree} of {total} rows, "
            "even if the file is old. Days listed is shown as the source sent it."
        )

    alike = Counter(details(home) for home in homes)
    copies = sum(n for key, n in alike.items() if n > 1 and None not in key)
    if copies:
        warnings.append(
            f"{copies} homes have the same year built, lot size, ARV and rent as a home at another "
            "address. They were kept separate, because matching details don't prove it's the same home."
        )
    return warnings


def details(home: Home) -> tuple:
    names = ("year_built", "lot_sqft", "arv_estimate", "rent_estimate_monthly")
    return tuple(home.values[name] for name in names)
