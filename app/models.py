"""The database tables. They work on both SQLite and Postgres."""
from datetime import UTC, date, datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, LargeBinary, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

PREVIEW, ACCEPTED, DISCARDED = "preview", "accepted", "discarded"


def now() -> datetime:
    return datetime.now(UTC)


class Number(TypeDecorator):
    """Reads whole numbers back as 4, not 4.0. Baths can still be 1.5."""
    impl = Float
    cache_ok = True

    def process_result_value(self, value, dialect):
        return int(value) if value is not None and float(value).is_integer() else value


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True), dict: JSON, list: JSON}


class Import(Base):
    __tablename__ = "imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str]
    file_hash: Mapped[str] = mapped_column(index=True)
    # Only for our records. Deferred, so it's never loaded unless asked for.
    original_file: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    uploaded_at: Mapped[datetime] = mapped_column(default=now)
    status: Mapped[str] = mapped_column(default=PREVIEW)
    report: Mapped[dict]


class Property(Base):
    __tablename__ = "properties"

    id: Mapped[int] = mapped_column(primary_key=True)
    import_id: Mapped[int] = mapped_column(ForeignKey("imports.id"), index=True)
    # The accepted home this one matched, if it was skipped.
    matched_id: Mapped[int | None] = mapped_column(ForeignKey("properties.id"))

    # Text that identifies a home is "" when unknown, because databases never
    # treat two NULLs as equal.
    address: Mapped[str]
    unit: Mapped[str]
    city: Mapped[str]
    state: Mapped[str]

    zip: Mapped[str | None]
    property_type: Mapped[str | None]
    status: Mapped[str | None]
    beds: Mapped[float | None] = mapped_column(Number)
    baths: Mapped[float | None] = mapped_column(Number)
    sqft: Mapped[float | None] = mapped_column(Number)
    year_built: Mapped[float | None] = mapped_column(Number)
    lot_sqft: Mapped[float | None] = mapped_column(Number)
    list_price: Mapped[float | None] = mapped_column(Number)
    arv_estimate: Mapped[float | None] = mapped_column(Number)
    repair_estimate: Mapped[float | None] = mapped_column(Number)
    rent_estimate_monthly: Mapped[float | None] = mapped_column(Number)
    days_listed: Mapped[float | None] = mapped_column(Number)
    first_listed_date: Mapped[date | None]

    came_from: Mapped[dict]
    level: Mapped[str]
    active: Mapped[bool] = mapped_column(default=False)


# The database itself refuses a second accepted copy of a home. Homes without a
# city or state are left out, because we can't tell if they're the same one.
known_and_active = text("active AND city <> '' AND state <> ''")
Index(
    "one_active_home", Property.address, Property.unit, Property.city, Property.state,
    unique=True, sqlite_where=known_and_active, postgresql_where=known_and_active,
)


class RawRecord(Base):
    __tablename__ = "raw_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    import_id: Mapped[int] = mapped_column(ForeignKey("imports.id"), index=True)
    property_id: Mapped[int | None] = mapped_column(ForeignKey("properties.id"), index=True)
    record_id: Mapped[str]
    source: Mapped[str]
    raw: Mapped[dict]
    problems: Mapped[list]
    set_aside: Mapped[bool]


class ReviewItem(Base):
    __tablename__ = "review_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    property_id: Mapped[int] = mapped_column(ForeignKey("properties.id"), index=True)
    field: Mapped[str]
    kind: Mapped[str]
    level: Mapped[str]
    message: Mapped[str]
    suggested_value: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="open")
    decided_value: Mapped[str | None]
    decided_at: Mapped[datetime | None]


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    import_id: Mapped[int] = mapped_column(ForeignKey("imports.id"), index=True)
    property_id: Mapped[int | None] = mapped_column(ForeignKey("properties.id"), index=True)
    record_id: Mapped[str]  # "" when it's about the whole home or import
    field: Mapped[str]
    old: Mapped[str]
    new: Mapped[str]
    reason: Mapped[str]
    who: Mapped[str]  # "system" or "manager"
    created_at: Mapped[datetime] = mapped_column(default=now)
