"""Saves and loads imports. All database queries live here."""
import hashlib
from collections import Counter, defaultdict
from dataclasses import asdict

from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clean import Change
from app.dedupe import Home
from app.export import VALUE_COLUMNS, ExportHome
from app.models import (
    ACCEPTED, DISCARDED, PREVIEW, AuditLog, Import, Property, RawRecord, ReviewItem,
)
from app.pipeline import GOOD, Result, level
from app.read_csv import CsvFile
from app.validate import INCOMPLETE, MUST_DECIDE, Problem, suggest_city


def hash_file(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- Reading ---

def list_imports(db: Session) -> list[Import]:
    return list(db.scalars(select(Import).order_by(Import.id.desc())))


def get_import(db: Session, import_id: int) -> Import | None:
    return db.get(Import, import_id)


def find_accepted(db: Session, file_hash: str) -> Import | None:
    return db.scalar(select(Import).where(Import.file_hash == file_hash, Import.status == ACCEPTED))


def get_set_aside(db: Session, import_id: int) -> list[RawRecord]:
    query = select(RawRecord).where(RawRecord.import_id == import_id, RawRecord.set_aside)
    return list(db.scalars(query.order_by(RawRecord.id)))


def find_matches(db: Session, import_id: int) -> dict[int, int]:
    """Homes in this import we already have: {new home's id: accepted home's id}.

    Homes missing a city or state never match: we can't be sure they're the same.
    """
    columns = (Property.id, Property.address, Property.unit, Property.city, Property.state)
    accepted = {tuple(key): id for id, *key in db.execute(select(*columns).where(Property.active))}
    new = db.execute(
        select(*columns).where(Property.import_id == import_id, ~Property.active)
    )
    return {
        id: accepted[tuple(key)] for id, *key in new
        if key[2] and key[3] and tuple(key) in accepted
    }


# --- Downloads ---

def exportable():
    """Accepted homes, except any the manager rejected."""
    rejected = select(ReviewItem.property_id).where(ReviewItem.status == "rejected")
    return Property.active & Property.id.not_in(rejected)


def count_downloads(db: Session) -> dict[str, int]:
    query = select(Property.level, func.count()).where(exportable()).group_by(Property.level)
    levels = {name: count for name, count in db.execute(query)}
    return {"ready": levels.get(GOOD, 0) + levels.get(INCOMPLETE, 0), "all": sum(levels.values())}


def get_export_homes(db: Session) -> list[ExportHome]:
    rows, problems = defaultdict(list), defaultdict(list)
    for property_id, source, record_id in db.execute(
        select(RawRecord.property_id, RawRecord.source, RawRecord.record_id)
        .join(Property, RawRecord.property_id == Property.id)
        .where(exportable()).order_by(RawRecord.id)
    ):
        rows[property_id].append((source, record_id))
    for item in db.scalars(
        select(ReviewItem).join(Property, ReviewItem.property_id == Property.id)
        .where(exportable(), ReviewItem.status == "open").order_by(ReviewItem.id)
    ):
        problems[item.property_id].append(
            Problem("", item.field, item.kind, item.level, item.message)
        )
    return [
        ExportHome(
            home.id, home.level, {name: getattr(home, name) for name in VALUE_COLUMNS},
            rows[home.id], problems[home.id],
        )
        for home in db.scalars(select(Property).where(exportable()).order_by(Property.id))
    ]


# --- Saving a preview ---

def save_preview(db: Session, filename: str, data: bytes, file: CsvFile, result: Result) -> int:
    """Save everything in one transaction, so a failure leaves nothing behind."""
    new_import = Import(
        filename=filename, file_hash=hash_file(data), original_file=data,
        report=build_report(file, result),
    )
    db.add(new_import)
    db.flush()  # gives it an id
    import_id = new_import.id

    homes = [new_property(import_id, home) for home in result.homes]
    db.add_all(homes)
    db.flush()
    property_ids = [home.id for home in homes]

    save_raw_records(db, import_id, result, property_ids)
    save_review_items(db, result, property_ids)
    save_history(db, import_id, result, property_ids)
    db.commit()
    return import_id


def build_report(file: CsvFile, result: Result) -> dict:
    levels = Counter(level(home) for home in result.homes)
    return {
        "rows": len(result.rows),
        "homes": len(result.homes),
        "good": levels[GOOD],
        "incomplete": levels[INCOMPLETE],
        "must_decide": levels[MUST_DECIDE],
        "fixed": dict(result.fixed.most_common()),
        "before": dict(result.before.most_common()),
        "after": dict(result.after),
        "sources": {name: list(score) for name, score in result.sources.items()},
        "warnings": result.warnings,
        "unreadable": file.unreadable,
    }


def new_property(import_id: int, home: Home) -> Property:
    values = dict(home.values)
    for name in ("unit", "city", "state"):
        values[name] = values[name] or ""
    return Property(import_id=import_id, came_from=home.came_from, level=level(home), **values)


def save_raw_records(db: Session, import_id: int, result: Result, property_ids: list[int]) -> None:
    home_of = {
        row["record_id"]: property_id
        for home, property_id in zip(result.homes, property_ids) for row in home.rows
    }
    save_many(db, RawRecord, [
        {
            "import_id": import_id, "property_id": home_of.get(r.row["record_id"]),
            "record_id": r.row["record_id"], "source": r.row["source"], "raw": r.raw,
            "problems": [asdict(p) for p in r.problems],
            "set_aside": r.row["record_id"] not in home_of,
        }
        for r in result.rows
    ])


def save_review_items(db: Session, result: Result, property_ids: list[int]) -> None:
    cities = Counter(row["city"] for home in result.homes for row in home.rows)
    save_many(db, ReviewItem, [
        {
            "property_id": property_id, "field": p.field, "kind": p.kind, "level": p.level,
            "message": p.message, "suggested_value": suggest(home, p, cities),
        }
        for home, property_id in zip(result.homes, property_ids) for p in home.problems
    ])


def suggest(home: Home, problem: Problem, cities: Counter) -> str | None:
    if problem.kind == "typo":
        return suggest_city(home.values["city"], cities)
    # A unit question is "is this the same home?", so there's no value to suggest.
    if problem.kind == "conflict" and problem.field != "unit":
        return str(home.values[problem.field])
    return None


def save_history(db: Session, import_id: int, result: Result, property_ids: list[int]) -> None:
    lines = [
        history_line(import_id, property_id, change)
        for home, property_id in zip(result.homes, property_ids) for change in home.changes
    ]
    lines += [history_line(import_id, None, c) for r in result.set_aside for c in r.changes]
    save_many(db, AuditLog, lines)


def history_line(import_id: int, property_id: int | None, change: Change, who="system") -> dict:
    return {"import_id": import_id, "property_id": property_id, "who": who, **asdict(change)}


def save_many(db: Session, table, lines: list[dict]) -> None:
    if lines:  # an empty list would insert one blank row
        db.execute(insert(table), lines)


# --- Accept or discard ---

def accept_import(db: Session, import_id: int) -> None:
    try:
        accept_once(db, import_id)
    except IntegrityError:
        # Another import with the same home was accepted at the same moment.
        # That one is saved now, so a second try sees it and skips the home.
        db.rollback()
        accept_once(db, import_id)


def accept_once(db: Session, import_id: int) -> None:
    if not change_status(db, import_id, ACCEPTED):
        return
    this_import = db.get_one(Import, import_id)
    same_file = select(Import.id).where(
        Import.file_hash == this_import.file_hash, Import.status == ACCEPTED, Import.id != import_id,
    )
    if db.scalar(same_file.limit(1)):
        db.rollback()  # it stays a preview, and its page explains why
        return

    matches = find_matches(db, import_id)
    if matches:
        db.execute(update(Property), [
            {"id": new_id, "matched_id": old_id} for new_id, old_id in matches.items()
        ])
        save_many(db, AuditLog, [
            history_line(import_id, new_id, Change(
                "", "home", "", "skipped", f"Already in your data as home {old_id}",
            ))
            for new_id, old_id in matches.items()
        ])
    db.execute(
        update(Property)
        .where(Property.import_id == import_id, Property.matched_id.is_(None))
        .values(active=True)
    )
    this_import.report = {**this_import.report, "skipped": len(matches)}
    db.commit()


def discard_import(db: Session, import_id: int) -> None:
    if change_status(db, import_id, DISCARDED):
        db.commit()


def change_status(db: Session, import_id: int, new: str) -> bool:
    """Only a preview can change, so clicking twice does nothing the second time."""
    changed = db.execute(
        update(Import).where(Import.id == import_id, Import.status == PREVIEW).values(status=new)
    ).rowcount
    if changed:
        change = Change("", "import", PREVIEW, new, f"Manager {new} this import")
        save_many(db, AuditLog, [history_line(import_id, None, change, who="manager")])
    return bool(changed)
