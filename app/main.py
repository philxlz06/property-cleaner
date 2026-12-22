from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import export, pipeline, store
from app.db import engine
from app.models import ACCEPTED, PREVIEW, Base
from app.read_csv import BadFile, read_csv

MAX_FILE_MB = 5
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
    field, _, kind = name.partition(": ")
    return f"{field}: {KINDS.get(kind, kind)}" if kind else name


templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
templates.env.filters.update(show_time=show_time, plain_problem=plain_problem)


def home_page(request: Request, db: Session, status_code=200, **message):
    page = {
        "imports": store.list_imports(db), "max_mb": MAX_FILE_MB,
        "downloads": store.count_downloads(db), **message,
    }
    return templates.TemplateResponse(request, "index.html", page, status_code=status_code)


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
        page["downloads"] = store.count_downloads(db)
    return templates.TemplateResponse(request, "import.html", page)


@app.post("/imports/{import_id}/accept")
def accept(db: Db, import_id: int):
    store.accept_import(db, import_id)
    return RedirectResponse(f"/imports/{import_id}", status_code=303)


@app.post("/imports/{import_id}/discard")
def discard(db: Db, import_id: int):
    store.discard_import(db, import_id)
    return RedirectResponse(f"/imports/{import_id}", status_code=303)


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
