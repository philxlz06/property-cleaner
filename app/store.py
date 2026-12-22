"""Saves and loads imports. All database queries live here."""
import hashlib
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date

from sqlalchemy import case, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import review
from app.clean import Change
from app.dedupe import Home
from app.export import VALUE_COLUMNS, ExportHome
from app.models import (
    ACCEPTED, DISCARDED, PREVIEW, AuditLog, Import, Property, RawRecord, ReviewItem, now,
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

def left_out():
    return Property.id.in_(select(ReviewItem.property_id).where(ReviewItem.status == "rejected"))


def exportable():
    """Accepted homes, except any the manager rejected."""
    return Property.active & ~left_out()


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


# --- Homes ---

@dataclass
class HomeCard:
    """A home with everything needed to show it."""
    home: Property
    rows: list[RawRecord]
    listed: dict[str, date | None]  # record_id -> the date we understood
    open_items: list[ReviewItem] = field(default_factory=list)
    closed_items: list[ReviewItem] = field(default_factory=list)

    @property
    def left_out(self) -> bool:
        return any(item.status == "rejected" for item in self.closed_items)


def load_cards(db: Session, ids: list[int]) -> list[HomeCard]:
    """In the same order as the ids."""
    rows, items, listed = defaultdict(list), defaultdict(list), defaultdict(dict)
    for row in db.scalars(
        select(RawRecord).where(RawRecord.property_id.in_(ids)).order_by(RawRecord.id)
    ):
        rows[row.property_id].append(row)
        # A date that was already in our format has no history line.
        listed[row.property_id][row.record_id] = row.raw.get("listed_date") or ""
    for item in db.scalars(
        select(ReviewItem).where(ReviewItem.property_id.in_(ids)).order_by(ReviewItem.id)
    ):
        items[item.property_id].append(item)
    for change in db.scalars(
        select(AuditLog).where(AuditLog.property_id.in_(ids), AuditLog.field == "listed_date")
        .order_by(AuditLog.id)
    ):
        listed[change.property_id][change.record_id] = change.new  # the last one counts

    homes = {home.id: home for home in db.scalars(select(Property).where(Property.id.in_(ids)))}
    return [
        HomeCard(
            homes[id], rows[id],
            {record: to_date(text) for record, text in listed[id].items()},
            [item for item in items[id] if item.status == "open"],
            [item for item in items[id] if item.status != "open"],
        )
        for id in ids
    ]


def to_date(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:  # blank, or a cell with only spaces, which is logged as "None"
        return None


def get_card(db: Session, home_id: int) -> HomeCard | None:
    accepted = db.scalar(select(Property.id).where(Property.id == home_id, Property.active))
    return load_cards(db, [home_id])[0] if accepted else None


def search_homes(db: Session, address: str, level_name: str, page: int, size: int):
    """One page of accepted homes, and how many there are in all."""
    where = [Property.active, Property.address.icontains(address, autoescape=True)]
    if level_name == "left out":
        where.append(left_out())
    elif level_name:
        where += [Property.level == level_name, ~left_out()]
    total = db.scalar(select(func.count()).select_from(Property).where(*where))
    query = select(Property, left_out()).where(*where).order_by(Property.address, Property.id)
    return db.execute(query.limit(size).offset((page - 1) * size)).all(), total


def get_history(db: Session, home: Property) -> list[AuditLog]:
    """Everything about this home, and when its import was accepted. Oldest first."""
    about_import = (AuditLog.import_id == home.import_id) & (AuditLog.field == "import")
    query = select(AuditLog).where((AuditLog.property_id == home.id) | about_import)
    return list(db.scalars(query.order_by(AuditLog.id)))


# --- Review ---

def queue_order(db: Session, import_id: int | None = None) -> list[tuple[int, int]]:
    """(home id, place) for every home with an open item: price, sqft, the rest, optional.

    With an import_id, only the homes that import added.
    """
    place = func.min(case(
        (ReviewItem.level != MUST_DECIDE, review.OPTIONAL),
        (ReviewItem.field == "list_price", 0), (ReviewItem.field == "sqft", 1), else_=2,
    ))
    query = (
        select(Property.id, place).join(ReviewItem, ReviewItem.property_id == Property.id)
        .where(exportable(), ReviewItem.status == "open")
        .group_by(Property.id).order_by(place, Property.id)
    )
    if import_id is not None:
        query = query.where(Property.import_id == import_id)
    return [(id, number) for id, number in db.execute(query)]


def home_of_item(db: Session, item_id: int) -> int | None:
    query = select(Property.id).join(ReviewItem, ReviewItem.property_id == Property.id)
    return db.scalar(query.where(ReviewItem.id == item_id, Property.active))


def decide(db: Session, item_id: int, action: str, typed: dict[str, str], checked: bool) -> None:
    """Save one decision in one transaction, or raise NotSaved and change nothing."""
    try:
        try:
            decide_once(db, item_id, action, typed, checked)
        except IntegrityError:
            # Another home took this address at the same moment. Now it's saved,
            # so a second try finds it and can say which home it is.
            db.rollback()
            decide_once(db, item_id, action, typed, checked)
    except review.NotSaved:
        db.rollback()
        raise


def decide_once(db: Session, item_id: int, action: str, typed: dict[str, str], checked: bool) -> None:
    home, item = lock_home(db, item_id)
    items = list(db.scalars(
        select(ReviewItem).where(ReviewItem.property_id == home.id).order_by(ReviewItem.id)
    ))
    if item.status != "open":
        raise review.NotSaved("Someone already decided this one, so nothing was changed.")
    if any(other.status == "rejected" for other in items):
        raise review.NotSaved("Someone already left this home out, so nothing was changed.")

    others = [other for other in items if other.status == "open" and other is not item]
    if action == "reject":
        close(item, "rejected", None)
        log(db, home, "home", "", "left out", f"Manager left this home out: {item.message}")
    else:
        others = change_values(db, home, item, others, action, typed, checked)
    update_level(home, others)
    db.commit()


def change_values(db, home, item, others, action, typed, checked) -> list[ReviewItem]:
    """Approve or edit. Returns the items that are still open afterwards."""
    before = {name: getattr(home, name) for name in VALUE_COLUMNS}
    if action == "approve":
        status, new = "approved", review.approved_values(item, before)
    elif action == "both_right":
        status, new, checked = "edited", review.both_right_values(item, before), True
    else:
        status, new = "edited", review.typed_values(item, typed)

    warnings = review.find_warnings(before, new)
    # If "doesn't add up" is still open, it asks this same question next.
    asked_next = status == "approved" and any(other.kind == "mismatch" for other in others)
    if warnings and not checked and not asked_next:
        raise review.NotSaved("Please check this before we save it.", warnings=warnings)
    if match := find_same_home(db, home, new):
        raise review.NotSaved("This would match a home you already have.", match=match)

    came_from = dict(home.came_from)
    reason = f"Manager {status}: {item.message}"
    if warnings and checked:
        reason += f". Checked by the manager: {'; '.join(warnings)}"
    for name, value in new.items():
        log(db, home, name, to_text(before[name]), to_text(value), reason)
        setattr(home, name, value)
        if value != before[name] or status == "edited":
            came_from[name] = "manager"
        if value is None:
            came_from.pop(name, None)
    home.came_from = came_from

    decided = " and ".join(review.show_value(name, value) or "blank" for name, value in new.items())
    close(item, status, decided)
    settled = review.also_settled(item, others, status, {**before, **new})
    for other in settled:
        close(other, status, decided)
        log(db, home, "review", "open", "settled", f"Answered by the same decision: {other.message}", "system")
    db.flush()  # a clash with another home shows up here
    return [other for other in others if other not in settled]


def reopen(db: Session, item_id: int) -> None:
    """Ask again. Changes only the item's status and the home's level, never the value."""
    home, item = lock_home(db, item_id)
    if item.status != "open":
        log(db, home, "review", item.status, "open", f"Manager reopened: {item.message}")
        item.status = "open"
        db.flush()
        open_items = select(ReviewItem).where(
            ReviewItem.property_id == home.id, ReviewItem.status == "open",
        )
        update_level(home, list(db.scalars(open_items)))
    db.commit()


def lock_home(db: Session, item_id: int) -> tuple[Property, ReviewItem]:
    """Make other decisions on this home wait, so its level is never worked out
    from items someone else is changing. Writing a row locks it on both databases."""
    home_id = home_of_item(db, item_id)
    db.execute(update(Property).where(Property.id == home_id).values(level=Property.level))
    fresh = {"populate_existing": True}
    return db.get_one(Property, home_id, **fresh), db.get_one(ReviewItem, item_id, **fresh)


def find_same_home(db: Session, home: Property, new: dict) -> Property | None:
    """The other accepted home this one would become, if any."""
    before = [home.unit, home.city, home.state]
    unit, city, state = after = [new.get(name, getattr(home, name)) for name in review.IDENTITY]
    if after == before or not city or not state:
        return None
    return db.scalar(select(Property).where(
        Property.active, Property.id != home.id, Property.address == home.address,
        Property.unit == unit, Property.city == city, Property.state == state,
    ))


def update_level(home: Property, open_items: list[ReviewItem]) -> None:
    # The pipeline's own rule, so there's only one place that defines levels.
    home.level = level(Home(values={}, rows=[], came_from={}, problems=open_items))


def close(item: ReviewItem, status: str, decided: str | None) -> None:
    item.status, item.decided_value, item.decided_at = status, decided, now()


def log(db: Session, home: Property, field: str, old: str, new: str, reason: str, who="manager") -> None:
    db.add(AuditLog(
        import_id=home.import_id, property_id=home.id, record_id="",
        field=field, old=old, new=new, reason=reason, who=who,
    ))


def to_text(value) -> str:
    return "" if value is None else str(value)
