from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Form, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import export, pipeline, review, store
from app.db import engine
from app.models import ACCEPTED, PREVIEW, Base
from app.clean import clean_number
from app.read_csv import BadFile, read_csv
from app.validate import INCOMPLETE, MUST_DECIDE

MAX_FILE_MB = 5
PAGE_SIZE = 50  # homes on one page
LEVELS = {
    pipeline.GOOD: "Ready", INCOMPLETE: "Ready, with a warning", MUST_DECIDE: "Needs a decision",
    "left out": "Left out",
}
KINDS = {
    "conflict": "sources disagree", "impossible": "can't be right", "typo": "possible typo",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="Property Data Cleaner", lifespan=lifespan)


def get_db():
    with Session(engine) as session:
        yield session


Db = Annotated[Session, Depends(get_db)]


def show_time(moment: datetime) -> str:
    """'Dec 22, 2026, 2:45 PM UTC'"""
    # SQLite forgets the timezone. Everything is saved in UTC.
    moment = moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)
    return f"{moment:%b} {moment.day}, {moment.year}, {moment.hour % 12 or 12}:{moment:%M %p} UTC"


def plain_problem(name: str) -> str:
    """'Price: conflict' -> 'Price: sources disagree'"""
    if name.endswith(": mismatch"):
        return "Price and square footage don't add up"
    field, _, kind = name.partition(": ")
    return f"{field}: {KINDS.get(kind, kind)}" if kind else name


templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
templates.env.filters.update(show_time=show_time, plain_problem=plain_problem)
templates.env.globals.update(
    show_value=review.show_value, fields_of=review.fields_of, approve_label=review.approve_label,
    names=review.NAMES, levels=LEVELS,
)


def render(request: Request, db: Session, template: str, status_code=200, **page):
    """Every page has the menu, which shows how many homes need a decision."""
    counts = store.count_downloads(db)
    page = {"downloads": counts, "need_decision": counts["all"] - counts["ready"], **page}
    return templates.TemplateResponse(request, template, page, status_code=status_code)


def home_page(request: Request, db: Session, status_code=200, **message):
    return render(
        request, db, "index.html", status_code,
        imports=store.list_imports(db), max_mb=MAX_FILE_MB, **message,
    )


@app.get("/")
def home(request: Request, db: Db):
    return home_page(request, db)


@app.post("/imports")
def upload(request: Request, db: Db, file: UploadFile | str | None = None):
    if not file or isinstance(file, str):
        return home_page(request, db, 400, error="Choose a CSV file first.")
    limit = MAX_FILE_MB * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        return home_page(request, db, 413, error=f"This file is over {MAX_FILE_MB} MB.")
    if already := store.find_accepted(db, store.hash_file(data)):
        return home_page(request, db, 409, already=already)

    try:
        csv_file = read_csv(data)
    except BadFile as error:
        return home_page(request, db, 400, error=str(error))
    result = pipeline.run(csv_file.rows, datetime.now(UTC).date())
    import_id = store.save_preview(db, file.filename or "Unnamed file", data, csv_file, result)
    return RedirectResponse(f"/imports/{import_id}", status_code=303)


@app.get("/imports/{import_id}")
def show_import(request: Request, db: Db, import_id: int):
    item = store.get_import(db, import_id)
    if not item:
        return home_page(request, db, 404, error="We couldn't find that import.")
    page = {"item": item, "report": item.report, "set_aside": store.get_set_aside(db, import_id)}
    if item.status == PREVIEW:
        page["already"] = store.find_accepted(db, item.file_hash)
        page["matches"] = len(store.find_matches(db, import_id))
    if item.status == ACCEPTED:
        page["still_open"] = count_needed(store.queue_order(db, import_id))
    return render(request, db, "import.html", **page)


@app.post("/imports/{import_id}/accept")
def accept(db: Db, import_id: int):
    store.accept_import(db, import_id)
    return RedirectResponse(f"/imports/{import_id}", status_code=303)


@app.post("/imports/{import_id}/discard")
def discard(db: Db, import_id: int):
    store.discard_import(db, import_id)
    return RedirectResponse(f"/imports/{import_id}", status_code=303)


@app.get("/review")
def review_queue(request: Request, db: Db, page: int = 1, import_id: int | None = None):
    only_import = None
    if import_id is not None:
        only_import = store.get_import(db, import_id)
        if not only_import:
            return message_page(request, db, "We couldn't find that import.")
    order = store.queue_order(db, import_id)
    pages = max(1, -(-len(order) // PAGE_SIZE))
    page = min(max(page, 1), pages)
    shown = order[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
    optional = {id for id, place in shown if review.is_optional(place)}
    cards = store.load_cards(db, [id for id, _ in shown])
    return render(
        request, db, "review.html", page=page, pages=pages, only_import=only_import,
        needed=[card for card in cards if card.home.id not in optional],
        optional=[card for card in cards if card.home.id in optional],
        needed_total=count_needed(order), optional_total=len(order) - count_needed(order),
    )


def count_needed(order: list[tuple[int, int]]) -> int:
    """How many homes in the queue need a decision."""
    return sum(not review.is_optional(place) for _, place in order)


@app.post("/review/{item_id}")
def decide(
    request: Request, db: Db, item_id: int, action: Annotated[str, Form()],
    value: Annotated[str, Form()] = "", sqft: Annotated[str, Form()] = "",
    checked: Annotated[str, Form()] = "", import_id: int | None = None,
):
    home_id = store.home_of_item(db, item_id)
    if not home_id or action not in ("approve", "edit", "both_right", "reject"):
        return message_page(request, db, "We couldn't find that question.")
    before = store.queue_order(db, import_id)
    typed = {"value": value, "sqft": sqft}
    try:
        # The tick only counts for the values it was shown with.
        store.decide(db, item_id, action, typed, checked == f"{value}|{sqft}")
    except review.NotSaved as problem:
        card = store.get_card(db, home_id)
        if action == "approve":  # show the suggestion in the box, ready to confirm
            item = next(i for i in card.open_items + card.closed_items if i.id == item_id)
            typed = {"value": item.suggested_value or "", "sqft": ""}
        return render(
            request, db, "not_saved.html", 409, card=card, item_id=item_id, problem=problem,
            typed=typed, import_id=import_id,
        )
    after = store.queue_order(db, import_id)
    next_id = review.next_home(before, after, home_id)
    return RedirectResponse(queue_place(after, next_id, import_id), 303)


def queue_place(
    order: list[tuple[int, int]], home_id: int | None, import_id: int | None = None,
) -> str:
    ids = [id for id, _ in order]
    only = "" if import_id is None else f"import_id={import_id}"
    if home_id not in ids:
        return f"/review?{only}" if only else "/review"
    page = ids.index(home_id) // PAGE_SIZE + 1
    return f"/review?{only}{'&' if only else ''}page={page}#home-{home_id}"


@app.post("/review/{item_id}/reopen")
def reopen(request: Request, db: Db, item_id: int):
    home_id = store.home_of_item(db, item_id)
    if not home_id:
        return message_page(request, db, "We couldn't find that question.")
    store.reopen(db, item_id)
    return RedirectResponse(f"/homes/{home_id}", status_code=303)


@app.get("/homes")
def list_homes(request: Request, db: Db, address: str = "", level: str = "", page: int = 1):
    level = level if level in LEVELS else ""
    address, page = address.strip(), max(page, 1)
    homes, total = store.search_homes(db, address, level, page, PAGE_SIZE)
    return render(
        request, db, "homes.html", homes=homes, total=total, address=address, level=level,
        page=page, pages=max(1, -(-total // PAGE_SIZE)),
    )


@app.get("/homes/{home_id}")
def show_home(request: Request, db: Db, home_id: int):
    card = store.get_card(db, home_id)
    if not card:
        return message_page(request, db, "We couldn't find that home.")
    uploaded = store.get_import(db, card.home.import_id).uploaded_at.date()
    days = {
        row.record_id: review.compare_days(
            card.listed[row.record_id], clean_number(row.raw.get("days_listed")),
            uploaded, datetime.now(UTC).date(),
        )
        for row in card.rows
    }
    return render(
        request, db, "home.html", card=card, days=days, history=store.get_history(db, card.home),
        columns=export.VALUE_COLUMNS,
        undecided={f for i in card.open_items if i.level == MUST_DECIDE for f in review.fields_of(i)},
        sources={row.record_id: row.source for row in card.rows},
        queue_link=queue_place(store.queue_order(db), home_id),
    )


def message_page(request: Request, db: Session, message: str):
    return render(request, db, "message.html", 404, message=message)


@app.get("/download/ready")
def download_ready(db: Db):
    return csv_download("ready-homes", export.ready_homes(store.get_export_homes(db)))


@app.get("/download/all")
def download_all(db: Db):
    return csv_download("all-homes", store.get_export_homes(db))


def csv_download(name: str, homes: list[export.ExportHome]) -> Response:
    filename = f"{name}-{datetime.now(UTC).date()}.csv"
    return Response(
        export.to_csv(homes).encode("utf-8-sig"),  # Excel needs the mark to read accents
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/health")
def health():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok", "database": engine.dialect.name}
