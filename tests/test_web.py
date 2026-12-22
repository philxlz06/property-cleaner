"""The upload flow, tested through the website with a temporary database."""
import csv
import io
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

from app import store
from app.main import app, show_time
from app.models import AuditLog, Import, Property, RawRecord, ReviewItem

SAMPLE = (Path(__file__).parent.parent / "data" / "messy-properties.csv").read_bytes()
HEADER = "record_id,address,city,state,zip,beds,baths,sqft,list_price,source\n"
OAK = "A1,1 Oak St,Dallas,TX,75201,4,1.5,1500,200000,Partner Feed\n"
ELM = "A2,2 Elm St,Dallas,TX,75201,3,2,1400,190000,Partner Feed\n"


@pytest.fixture
def engine(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine, monkeypatch):
    monkeypatch.setattr("app.main.engine", engine)  # never local.db or DATABASE_URL
    with TestClient(app) as client:
        yield client


@pytest.fixture
def db(client, engine):
    with Session(engine) as session:
        yield session


def upload(client, data, name="homes.csv"):
    data = data.encode() if isinstance(data, str) else data
    return client.post("/imports", files={"file": (name, data, "text/csv")})


def count(db, table, *where):
    db.rollback()  # see what the website saved since the last look
    return db.scalar(select(func.count()).select_from(table).where(*where))


def test_upload_shows_a_preview(client, db):
    page = upload(client, SAMPLE)
    assert page.status_code == 200
    assert page.url.path == "/imports/1"
    for number in ("187", "120", "107", "13"):
        assert f"<strong>{number}</strong>" in page.text
    assert "21 of 31" in page.text
    assert "Price: sources disagree" in page.text
    assert "conflict" not in page.text
    assert "This is a preview" in page.text
    assert "homes.csv" in client.get("/").text

    assert count(db, RawRecord) == 187
    assert count(db, RawRecord, RawRecord.property_id.is_(None)) == 0
    assert count(db, Property) == 120
    assert count(db, AuditLog) > 0


def test_original_file_is_kept_but_not_loaded_in_lists(client, db, engine):
    upload(client, SAMPLE)
    assert db.scalar(select(Import.original_file)) == SAMPLE

    queries = []
    event.listen(engine, "before_cursor_execute", lambda *args: queries.append(args[2]))
    client.get("/")
    client.get("/imports/1")
    assert queries
    assert not any("original_file" in query for query in queries)


def test_whole_numbers_have_no_decimal(client, db):
    upload(client, HEADER + OAK)
    home = db.scalar(select(Property))
    assert (str(home.beds), str(home.baths), str(home.list_price)) == ("4", "1.5", "200000")


def test_times_are_shown_in_plain_form():
    assert show_time(datetime(2026, 12, 22, 14, 45, tzinfo=UTC)) == "Dec 22, 2026, 2:45 PM UTC"
    assert show_time(datetime(2026, 1, 5, 0, 3)) == "Jan 5, 2026, 12:03 AM UTC"


def test_suggestions_are_saved(client, db):
    rows = (
        OAK + "A3,1 Oak St,Dallas,TX,75201,4,1.5,1500,250000,Legacy\n"
        + ELM + "A4,3 Fir St,Dalas,TX,75201,3,2,1400,190000,Legacy\n"
    )
    upload(client, HEADER + rows)
    found = {(i.field, i.kind): i.suggested_value for i in db.scalars(select(ReviewItem))}
    assert found["list_price", "conflict"] == "200000"
    assert found["city", "typo"] == "Dallas"


@pytest.mark.parametrize("data, message", [
    (b"", "This file is empty."),
    (b"PK\x03\x04", "Save it as CSV"),
    (b"name,price\nx,1\n", "missing a column we need"),
])
def test_bad_file_is_explained(client, db, data, message):
    page = upload(client, data)
    assert page.status_code == 400
    assert message in page.text
    assert count(db, Import) == 0


def test_no_file_chosen(client):
    page = client.post("/imports", files={"file": ("", b"")})
    assert page.status_code == 400
    assert "Choose a CSV file first" in page.text
    assert client.post("/imports").status_code == 400


def test_file_over_5_mb_is_refused(client, db):
    page = upload(client, b"x" * (5 * 1024 * 1024 + 1))
    assert page.status_code == 413
    assert "over 5 MB" in page.text
    assert count(db, Import) == 0


def test_failed_save_leaves_nothing_behind(client, db, monkeypatch):
    def fail(*args):
        raise RuntimeError("database went away")

    monkeypatch.setattr(store, "save_history", fail)
    with pytest.raises(RuntimeError):
        upload(client, SAMPLE)
    for table in (Import, Property, RawRecord, ReviewItem, AuditLog):
        assert count(db, table) == 0


def test_rows_we_cannot_use_are_listed_with_the_reason(client, db):
    page = upload(client, HEADER + OAK + "A9,,Dallas,TX,75201,3,2,1400,190000,Legacy\nA10,too,short\n")
    assert "A9 (Legacy System)" in page.text
    assert "No street address" in page.text
    assert "Line 4 has 3 values" in page.text
    assert count(db, RawRecord, RawRecord.set_aside) == 1
    # Its history must still lead back to the import, as it has no home.
    assert count(db, AuditLog, AuditLog.record_id == "A9", AuditLog.import_id == 1) > 0


def test_text_from_the_file_cannot_become_html(client):
    page = upload(client, HEADER + OAK.replace("Partner Feed", "<b>hi</b>"), name="<i>x</i>.csv")
    assert "<i>x</i>" not in page.text
    assert "<b>" not in page.text.lower()


def test_preview_does_not_affect_accepted_homes(client, db):
    upload(client, HEADER + OAK)
    client.post("/imports/1/accept")
    upload(client, HEADER + OAK.replace("200000", "300000") + ELM)

    accepted = db.scalars(select(Property).where(Property.active)).all()
    assert [(h.address, h.list_price) for h in accepted] == [("1 Oak St", 200000)]


def test_accept(client, db):
    upload(client, SAMPLE)
    assert count(db, Property, Property.active) == 0
    page = client.post("/imports/1/accept")
    assert page.url.path == "/imports/1"
    assert "120 homes were added" in page.text
    assert "/imports/1/accept" not in page.text
    assert count(db, Property, Property.active) == 120
    assert count(db, AuditLog, AuditLog.who == "manager") == 1


def test_discard(client, db):
    upload(client, SAMPLE)
    page = client.post("/imports/1/discard")
    assert "Discarded" in page.text
    client.post("/imports/1/discard")
    client.post("/imports/1/accept")  # too late, it was discarded
    assert count(db, Property, Property.active) == 0
    assert count(db, RawRecord) == 187  # nothing is deleted
    assert count(db, AuditLog, AuditLog.who == "manager") == 1


def test_accept_twice_is_harmless(client, db):
    upload(client, SAMPLE)
    first = client.post("/imports/1/accept")
    history = count(db, AuditLog)
    second = client.post("/imports/1/accept")
    client.post("/imports/1/discard")  # also does nothing now
    assert second.text == first.text == client.get("/imports/1").text
    assert count(db, Property, Property.active) == 120
    assert count(db, AuditLog) == history


def test_same_file_twice(client, db):
    upload(client, SAMPLE)
    client.post("/imports/1/accept")
    page = upload(client, SAMPLE, name="renamed.csv")
    assert page.status_code == 409
    assert "already imported this file" in page.text
    assert count(db, Import) == 1


def test_discarded_file_can_be_uploaded_again(client):
    upload(client, SAMPLE)
    client.post("/imports/1/discard")
    assert "This is a preview" in upload(client, SAMPLE).text


def test_two_previews_of_one_file_can_only_be_accepted_once(client, db):
    upload(client, SAMPLE)
    upload(client, SAMPLE)
    client.post("/imports/1/accept")
    page = client.post("/imports/2/accept")
    assert "already imported this same file" in page.text
    assert db.get(Import, 2).status == "preview"
    assert count(db, Property, Property.active) == 120
    assert count(db, AuditLog, AuditLog.who == "manager") == 1


def test_homes_we_already_have_are_skipped(client, db):
    upload(client, HEADER + OAK)
    # Both are previews at once, so the match only exists by the time we accept.
    upload(client, HEADER + OAK.replace("200000", "300000").replace("1 Oak St", "1 OAK STREET") + ELM)
    client.post("/imports/1/accept")
    assert "You already have 1 of these homes" in client.get("/imports/2").text

    page = client.post("/imports/2/accept")
    assert "1 homes were added" not in page.text
    assert "1 home was added" in page.text
    assert "1 was skipped" in page.text
    homes = db.scalars(select(Property).where(Property.active).order_by(Property.id)).all()
    assert [(h.address, h.list_price) for h in homes] == [("1 Oak St", 200000), ("2 Elm St", 190000)]
    skipped = db.scalar(select(Property).where(~Property.active))
    assert skipped.matched_id == homes[0].id
    assert count(db, AuditLog, AuditLog.new == "skipped") == 1


def test_homes_without_a_city_are_never_matched(client, db):
    upload(client, HEADER + OAK.replace("Dallas", ""))
    upload(client, HEADER + OAK.replace("Dallas", "").replace("200000", "300000"))
    client.post("/imports/1/accept")
    client.post("/imports/2/accept")
    assert count(db, Property, Property.active) == 2


def test_accept_tries_again_when_another_import_wins_the_race(client, db, monkeypatch):
    upload(client, HEADER + OAK)
    upload(client, HEADER + OAK + ELM)
    client.post("/imports/1/accept")
    real, calls = store.find_matches, []

    def miss_the_first_time(*args):
        calls.append(args)
        return {} if len(calls) == 1 else real(*args)

    monkeypatch.setattr(store, "find_matches", miss_the_first_time)
    client.post("/imports/2/accept")
    assert len(calls) == 2
    assert count(db, Property, Property.active) == 2
    assert count(db, AuditLog, AuditLog.who == "manager") == 2


def download(client, name):
    page = client.get(f"/download/{name}")
    assert page.status_code == 200
    return list(csv.DictReader(io.StringIO(page.content.decode("utf-8-sig"))))


def test_downloads_of_the_sample_file(client):
    upload(client, SAMPLE)
    results = client.post("/imports/1/accept").text
    for page in (results, client.get("/").text):
        assert "Download ready homes (107)" in page
        assert "Download all homes (120)" in page

    ready, everything = download(client, "ready"), download(client, "all")
    assert (len(ready), len(everything)) == (107, 120)
    assert not any(home["needs_review"] for home in ready)
    assert sum(bool(home["warnings"]) for home in ready) == 39
    assert sum(bool(home["needs_review"]) for home in everything) == 13

    # Three sources disagree on this home's price.
    assert "7562 Magnolia Blvd" not in [home["address"] for home in ready]
    [conflict] = [home for home in everything if home["address"] == "7562 Magnolia Blvd"]
    assert conflict["list_price"] == ""
    assert conflict["sqft"] == "1453"
    assert "Sources disagree on price" in conflict["needs_review"]
    assert sum(len(home["source_records"].split("; ")) for home in everything) == 187


def test_download_filename_has_the_date(client):
    header = client.get("/download/ready").headers["content-disposition"]
    assert header == f'attachment; filename="ready-homes-{datetime.now(UTC).date()}.csv"'


def test_previews_and_discarded_imports_are_never_exported(client):
    upload(client, HEADER + OAK)
    upload(client, HEADER + ELM)
    client.post("/imports/2/discard")
    assert download(client, "ready") == download(client, "all") == []
    for path in ("/", "/imports/1", "/imports/2"):
        assert "/download/" not in client.get(path).text

    client.post("/imports/1/accept")
    assert [home["address"] for home in download(client, "all")] == ["1 Oak St"]


def test_downloads_cover_every_accepted_import(client):
    upload(client, HEADER + OAK)
    upload(client, HEADER + OAK.replace("200000", "300000") + ELM)
    client.post("/imports/1/accept")
    client.post("/imports/2/accept")
    homes = download(client, "all")
    assert [(h["address"], h["list_price"]) for h in homes] == [
        ("1 Oak St", "200000"), ("2 Elm St", "190000"),
    ]
    assert homes[0]["source_records"] == "A1"  # the skipped copy isn't a source


def test_rejected_homes_are_in_neither_file(client, db):
    upload(client, HEADER + OAK + ELM)
    client.post("/imports/1/accept")
    db.scalars(select(ReviewItem).order_by(ReviewItem.id)).first().status = "rejected"
    db.commit()
    assert [home["address"] for home in download(client, "ready")] == ["2 Elm St"]
    assert [home["address"] for home in download(client, "all")] == ["2 Elm St"]
    assert "Download all homes (1)" in client.get("/").text


def test_formulas_in_a_file_are_safe_in_the_download(client):
    upload(client, HEADER + OAK.replace("Partner Feed", "=1+1").replace("A1", "@x"))
    client.post("/imports/1/accept")
    [home] = download(client, "all")
    assert (home["sources"], home["source_records"]) == ("'=1+1", "'@x")


def test_unknown_import(client):
    assert client.get("/imports/99").status_code == 404
    assert client.post("/imports/99/accept").status_code == 404
