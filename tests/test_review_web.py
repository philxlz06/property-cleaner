"""The review queue and home pages, tested through the website."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app import store
from app.models import AuditLog, Property, ReviewItem
from tests.helpers import ELM, HEADER, OAK, SAMPLE, count, download, upload

FULL_HEADER = (
    "record_id,address,city,state,zip,property_type,beds,baths,sqft,year_built,lot_sqft,list_price,"
    "arv_estimate,repair_estimate,rent_estimate_monthly,days_listed,source,listed_date\n"
)


def row(record_id="B1", address="1 Oak St", city="Dallas", state="TX", zip="75201", type="Condo",
        beds=3, sqft=1500, price=200000, source="Legacy", listed="2026-05-01"):
    """A row with nothing wrong, unless a test changes something."""
    return (
        f"{record_id},{address},{city},{state},{zip},{type},{beds},2,{sqft},1990,5000,\"{price}\","
        f"250000,20000,1800,10,{source},{listed}\n"
    )


CONFLICT = row(price="$322,000") + row("B2", price=341000, source="County Records", listed="2026-04-01")


def accept(client, *rows, number=1):
    upload(client, FULL_HEADER + "".join(rows))
    client.post(f"/imports/{number}/accept")


def decide(client, item, action, **typed):
    return client.post(f"/review/{item.id}", data={"action": action, **typed})


def items(db):
    db.rollback()
    return db.scalars(select(ReviewItem).order_by(ReviewItem.id)).all()


def home(db, id=1):
    db.rollback()
    return db.get(Property, id)


def manager_log(db):
    query = select(AuditLog).where(AuditLog.who == "manager", AuditLog.field != "import")
    return [(a.field, a.old, a.new) for a in db.scalars(query.order_by(AuditLog.id))]


# --- The queue ---

def test_queue_of_the_sample_file(client):
    upload(client, SAMPLE)
    assert "Nothing to review" in client.get("/review").text  # still a preview
    client.post("/imports/1/accept")
    page = client.get("/review").text
    assert "13 homes need a decision" in page
    assert "39 have only missing or doubtful details" in page
    # 13 + 39 homes don't fit on one page of 50, and none appears twice.
    assert page.count('<article id="home-') == 50
    assert client.get("/review?page=2").text.count('<article id="home-') == 2
    assert client.get("/review?page=99").status_code == 200
    for path in ("/", "/homes", "/imports/1", "/homes/1"):
        assert "Review (13 need a decision)" in client.get(path).text


def test_queue_shows_every_source_and_puts_price_first(client):
    accept(
        client, row("B3", "3 Elm St", beds=99), row("B4", "4 Elm St", sqft=5),
        row("B5", "5 Elm St", beds=""), CONFLICT,
    )
    page = client.get("/review").text
    order = [page.index(f'id="home-{id}"') for id in (4, 2, 1, 3)]
    assert order == sorted(order)
    assert page.index("Need a decision</h2>") < order[0] < page.index("Missing details</h2>") < order[3]
    for text in ("$322,000", "341000", "County Records", "May 1, 2026", "Apr 1, 2026", "B2", "Use $322,000"):
        assert text in page


# --- Review only one import ---

def accept_two_files(client):
    """Homes 1 and 2 come from first.csv, homes 3 and 4 from second.csv. All need a price."""
    for number, name in enumerate(("first.csv", "second.csv"), start=1):
        rows = [row(f"B{i}", f"{number}{i} Oak St", price=12) for i in (1, 2)]
        upload(client, FULL_HEADER + "".join(rows), name)
        client.post(f"/imports/{number}/accept")


def shown_homes(page):
    return [id for id in range(1, 5) if f'<article id="home-{id}"' in page.text]


def test_review_can_show_one_import(client):
    accept_two_files(client)
    page = client.get("/review?import_id=2")
    assert shown_homes(page) == [3, 4]
    assert "Showing only homes from <strong>second.csv</strong>" in page.text
    assert '<a href="/review">See all files</a>' in page.text
    assert "2 homes need a decision" in page.text
    assert "Review (4 need a decision)" in page.text  # the menu counts everything

    everything = client.get("/review")
    assert shown_homes(everything) == [1, 2, 3, 4]
    assert "4 homes need a decision" in everything.text
    assert "Showing only" not in everything.text
    assert client.get("/review?import_id=99").status_code == 404


def test_the_results_button_counts_only_its_own_file(client, db):
    accept_two_files(client)
    decide(client, items(db)[2], "approve")
    page = client.get("/imports/2").text
    assert '<a href="/review?import_id=2" role="button">Review 1 home</a>' in page
    assert "Review (3 need a decision)" in page
    assert 'href="/review?import_id=1" role="button">Review 2 homes</a>' in client.get("/imports/1").text
    decide(client, items(db)[3], "approve")
    assert 'href="/review?import_id=2"' not in client.get("/imports/2").text


def test_decisions_stay_in_the_filter(client, db):
    accept_two_files(client)
    third, fourth = items(db)[2:]
    # Every button on the page keeps the filter.
    page = client.get("/review?import_id=2").text
    assert page.count('action="/review/') == page.count('?import_id=2" method="post"') > 0

    def approve(item):
        url = f"/review/{item.id}?import_id=2"
        return client.post(url, data={"action": "approve"}, follow_redirects=False).headers["location"]

    # The last home in the file goes back to the file's first, not to another file's.
    assert approve(fourth) == "/review?import_id=2&page=1#home-3"
    assert approve(third) == "/review?import_id=2"
    page = client.get("/review?import_id=2")
    assert shown_homes(page) == []
    assert "Nothing to review" in page.text
    assert "See all files" in page.text


def test_a_refused_decision_stays_in_the_filter(client, db):
    accept_two_files(client)
    page = client.post(
        f"/review/{items(db)[2].id}?import_id=2", data={"action": "edit", "value": "9000000"},
    )
    assert page.status_code == 409
    assert page.text.count('action="/review/') == page.text.count('?import_id=2" method="post"') > 0
    assert '<a href="/review?import_id=2">Back to the review queue</a>' in page.text


def test_page_links_stay_in_the_filter(client, monkeypatch):
    monkeypatch.setattr("app.main.PAGE_SIZE", 1)
    accept_two_files(client)
    first = client.get("/review?import_id=2")
    assert "Page 1 of 2" in first.text
    assert 'href="?page=2&amp;import_id=2"' in first.text
    assert shown_homes(client.get("/review?page=2&import_id=2")) == [4]


# --- Approve, edit, reject ---

def test_approve_uses_the_suggestion(client, db):
    accept(client, CONFLICT)
    assert download(client, "ready") == []
    decide(client, items(db)[0], "approve")
    [item] = items(db)
    assert (item.status, item.decided_value) == ("approved", "$322,000")
    assert item.decided_at
    assert (home(db).list_price, home(db).level) == (322000, "good")
    assert [h["list_price"] for h in download(client, "ready")] == ["322000"]
    assert manager_log(db) == [("list_price", "322000", "322000")]


def test_approve_without_a_suggestion_exports_a_blank(client, db):
    accept(client, row(price=12))
    assert "Export without a price" in client.get("/review").text
    decide(client, items(db)[0], "approve")
    [line] = download(client, "ready")
    assert (line["list_price"], line["sqft"], line["needs_review"]) == ("", "1500", "")


def test_edit(client, db):
    accept(client, CONFLICT)
    decide(client, items(db)[0], "edit", value="$330,000")
    assert (items(db)[0].status, home(db).list_price) == ("edited", 330000)
    assert manager_log(db) == [("list_price", "322000", "330000")]
    assert "Entered by manager" in client.get("/homes/1").text


def test_edit_outside_the_limits_needs_a_tick(client, db):
    accept(client, CONFLICT)
    [item] = items(db)
    page = decide(client, item, "edit", value="9000000")
    assert page.status_code == 409
    assert "too high to be real" in page.text
    assert "I checked, this is right" in page.text
    # A tick given for one value doesn't cover another.
    assert decide(client, item, "edit", value="8000000", checked="9000000|").status_code == 409
    assert (items(db)[0].status, home(db).list_price, manager_log(db)) == ("open", 322000, [])

    decide(client, item, "edit", value="9000000", checked="9000000|")
    assert (items(db)[0].status, home(db).list_price) == ("edited", 9000000)
    reason = db.scalar(select(AuditLog.reason).where(AuditLog.new == "9000000"))
    assert "Checked by the manager: Price of $9,000,000 is too high" in reason


def test_text_that_is_not_a_number_is_never_saved(client, db):
    accept(client, CONFLICT)
    page = decide(client, items(db)[0], "edit", value="<b>cheap", checked="<b>cheap|")
    assert page.status_code == 409
    assert "a number we can read" in page.text
    assert "<b>cheap" not in page.text
    assert items(db)[0].status == "open"


def test_reject_leaves_the_home_out(client, db):
    accept(client, CONFLICT, row("B3", "3 Elm St"))
    decide(client, items(db)[0], "reject")
    assert items(db)[0].status == "rejected"
    assert [h["address"] for h in download(client, "all")] == ["3 Elm St"]
    assert manager_log(db) == [("home", "", "left out")]
    assert "Nothing to review" in client.get("/review").text
    assert "Left out" in client.get("/homes/1").text
    assert ">1 Oak St" in client.get("/homes?level=left+out").text


def test_level_waits_for_every_required_item(client, db):
    accept(client, row(price=12, sqft=5, beds=""))
    by_field = {item.field: item for item in items(db)}
    page = decide(client, by_field["list_price"], "edit", value="200000")
    assert page.url.path == "/review"
    assert home(db).level == "must decide"
    decide(client, by_field["sqft"], "edit", value="1500")
    assert home(db).level == "incomplete"
    assert [h["list_price"] for h in download(client, "ready")] == ["200000"]
    decide(client, by_field["beds"], "approve")
    assert home(db).level == "good"


def test_after_a_decision_the_next_home_is_shown(client, db):
    accept(client, row(price=12), row("B2", "2 Elm St", price=12))
    page = client.post(f"/review/{items(db)[0].id}", data={"action": "approve"}, follow_redirects=False)
    assert page.headers["location"] == "/review?page=1#home-2"


def test_deciding_twice_changes_nothing(client, db):
    accept(client, CONFLICT)
    [item] = items(db)
    decide(client, item, "edit", value="330000")
    history = count(db, AuditLog)
    for action in ("approve", "edit", "reject"):
        page = decide(client, item, action, value="1000000")
        assert page.status_code == 409
        assert "Someone already decided this one" in page.text
    assert (items(db)[0].status, home(db).list_price) == ("edited", 330000)
    assert count(db, AuditLog) == history


def test_a_failed_decision_saves_nothing(client, db, monkeypatch):
    accept(client, CONFLICT)

    def fail(*args):
        raise RuntimeError("database went away")

    monkeypatch.setattr(store, "update_level", fail)
    with pytest.raises(RuntimeError):
        decide(client, items(db)[0], "edit", value="330000")
    assert (items(db)[0].status, home(db).list_price, manager_log(db)) == ("open", 322000, [])


def test_previews_and_unknown_items_cannot_be_decided(client, db):
    upload(client, FULL_HEADER + CONFLICT)
    assert decide(client, items(db)[0], "approve").status_code == 404
    assert client.post("/review/1/reopen").status_code == 404
    assert client.get("/homes/1").status_code == 404
    assert client.post("/review/99", data={"action": "approve"}).status_code == 404
    assert items(db)[0].status == "open"


# --- Price and square footage together ---

def test_both_are_right(client, db):
    accept(client, row(price=14400, sqft=2470))
    [item] = items(db)
    assert "Both are right: $14,400 and 2,470 sqft" in client.get("/review").text
    decide(client, item, "both_right")
    assert (items(db)[0].status, items(db)[0].decided_value) == ("edited", "$14,400 and 2,470")
    [line] = download(client, "ready")
    assert (line["list_price"], line["sqft"]) == ("14400", "2470")


def test_edit_one_of_the_two(client, db):
    accept(client, row(price=14400, sqft=2470))
    decide(client, items(db)[0], "edit", value="144000", sqft="2470")
    assert (home(db).list_price, home(db).sqft, home(db).level) == (144000, 2470, "good")


def test_a_wrong_price_does_not_remove_a_good_rent(client, db):
    accept(client, row(price=14400, sqft=2470))  # rent is $1,800
    assert home(db).rent_estimate_monthly == 1800
    decide(client, items(db)[0], "edit", value="144000", sqft="2470")
    [line] = download(client, "ready")
    assert (line["list_price"], line["rent_estimate_monthly"], line["warnings"]) == ("144000", "1800", "")


def test_one_of_the_two_can_be_left_blank(client, db):
    accept(client, row(price=14400, sqft=2470))
    assert decide(client, items(db)[0], "edit", value="", sqft=" ").status_code == 409
    decide(client, items(db)[0], "edit", value="", sqft="2470")
    assert (home(db).list_price, home(db).sqft) == (None, 2470)


def test_approve_leaves_both_blank(client, db):
    accept(client, row(price=14400, sqft=2470))
    decide(client, items(db)[0], "approve")
    assert (home(db).list_price, home(db).sqft, home(db).level) == (None, None, "good")


def test_a_new_price_also_settles_the_mismatch(client, db):
    accept(client, row(price=14400, sqft=2470), row("B2", price=144000, sqft=2470, listed="2026-04-01"))
    conflict, mismatch = items(db)
    assert (conflict.kind, mismatch.kind) == ("conflict", "mismatch")
    decide(client, conflict, "approve")  # still $14,400, so the second question stands
    assert [item.status for item in items(db)] == ["approved", "open"]
    client.post(f"/review/{conflict.id}/reopen")
    decide(client, conflict, "edit", value="144000")
    assert [item.status for item in items(db)] == ["edited", "edited"]
    assert home(db).level == "good"
    assert count(db, AuditLog, AuditLog.new == "settled", AuditLog.who == "system") == 1


# --- City, state and unit ---

def test_a_missing_city_can_only_be_typed_or_left_out(client, db):
    accept(client, row(city=""))
    assert 'value="approve"' not in client.get("/review").text
    assert decide(client, items(db)[0], "approve").status_code == 409
    decide(client, items(db)[0], "edit", value="ft worth")
    assert (home(db).city, home(db).level) == ("Fort Worth", "good")


def test_keeping_a_separate_home_keeps_its_unit(client, db):
    accept(
        client, row(address="1 Oak St Apt 4", type="Single Family"),
        row("B2", "1 Oak St Apt 5", type="Single Family"),
    )
    page = client.get("/review").text
    assert "Keep as a separate home" in page
    assert "1 Oak St Apt 5" in page
    decide(client, items(db)[0], "approve")
    assert (home(db).unit, home(db).level) == ("4", "good")


def test_a_fix_that_matches_another_home_is_not_saved(client, db):
    accept(client, row(), row("B2", city=""), row("B3", "1 Oak St Apt 4", "Austin"), row("B4", city="Austin"))
    missing_city = next(item for item in items(db) if item.field == "city")
    page = decide(client, missing_city, "edit", value="Dallas")
    assert page.status_code == 409
    assert "match a home you already have" in page.text
    assert 'href="/homes/1"' in page.text
    assert "Leave this home out" in page.text
    assert (home(db, 2).city, count(db, Property, Property.active)) == ("", 4)

    no_unit = next(item for item in items(db) if item.field == "unit")
    assert 'href="/homes/3"' in decide(client, no_unit, "edit", value="#4").text
    assert manager_log(db) == []


def test_a_match_saved_at_the_same_moment_is_also_caught(client, db, monkeypatch):
    accept(client, row(), row("B2", city=""))
    real, calls = store.find_same_home, []

    def miss_the_first_time(*args):
        calls.append(args)
        return None if len(calls) == 1 else real(*args)

    monkeypatch.setattr(store, "find_same_home", miss_the_first_time)
    page = decide(client, items(db)[0], "edit", value="Dallas")
    assert page.status_code == 409
    assert "match a home you already have" in page.text
    assert home(db, 2).city == ""


# --- Reopen ---

def test_reopen_keeps_the_value(client, db):
    accept(client, row(price=12))
    [item] = items(db)
    decide(client, item, "edit", value="200000")
    page = client.post(f"/review/{item.id}/reopen")
    assert page.url.path == "/homes/1"
    assert (items(db)[0].status, home(db).list_price, home(db).level) == ("open", 200000, "must decide")
    assert manager_log(db)[-1] == ("review", "edited", "open")
    # Undecided again, so the price is held back. The square footage was never in doubt.
    assert download(client, "ready") == []
    assert [(h["list_price"], h["sqft"]) for h in download(client, "all")] == [("", "1500")]

    history = count(db, AuditLog)
    client.post(f"/review/{item.id}/reopen")
    assert count(db, AuditLog) == history


def test_reopen_brings_back_a_home_that_was_left_out(client, db):
    accept(client, CONFLICT)
    [item] = items(db)
    decide(client, item, "reject")
    client.post(f"/review/{item.id}/reopen")
    assert len(download(client, "all")) == 1
    assert "1 home needs a decision" in client.get("/review").text


# --- Home pages ---

def test_list_of_homes(client):
    upload(client, SAMPLE)
    assert "0 homes" in client.get("/homes").text
    client.post("/imports/1/accept")
    assert "120 homes" in client.get("/homes").text
    assert "Page 1 of 3" in client.get("/homes").text
    assert "13 homes" in client.get("/homes?level=must+decide").text
    page = client.get("/homes?address=magnolia+blvd&level=must+decide").text
    assert "1 home<" in page
    assert "7562 Magnolia Blvd" in page
    assert "0 homes" in client.get("/homes?address=%25").text  # % is not a wildcard


def test_every_page_of_the_sample_opens(client):
    upload(client, SAMPLE)
    client.post("/imports/1/accept")
    for id in range(1, 121):
        assert client.get(f"/homes/{id}").status_code == 200


def test_home_story(client, db):
    accept(client, row(address="1 OAK STREET", price="$200,000", listed="2026-05-01"))
    page = client.get("/homes/1").text
    for text in ("ARV estimate", "Repair estimate", "Rent estimate", "Legacy System (B1)",
                 "1 OAK STREET", "$200,000", "Standardized address", "Manager accepted this import"):
        assert text in page
    assert page.index("Standardized address") < page.index("Manager accepted this import")
    days = (datetime.now(UTC).date() - datetime(2026, 5, 1).date()).days
    assert f"<td>{days:,}</td>" in page
    assert ("match: " in page) == (abs(days - 10) > 7)


def test_days_listed_says_when_it_does_not_match_the_dates(client):
    today = datetime.now(UTC).date()
    accept(
        client, row(listed="2026-01-01"),  # 10 days listed can't be right
        row("B2", "2 Elm St", listed=today - timedelta(days=10)), row("B3", "3 Elm St", listed=""),
    )
    note = "Doesn't match the listed dates. See below."
    pages = [client.get(f"/homes/{id}").text for id in (1, 2, 3)]
    assert all("<td>Days listed (as the source reported)</td>" in page for page in pages)
    assert [note in page for page in pages] == [True, False, False]


def test_a_date_with_only_spaces_does_not_break_the_page(client):
    accept(client, row(listed="  "))
    page = client.get("/homes/1")
    assert page.status_code == 200
    assert "(unknown)" in page.text


def test_a_skipped_copy_has_no_page(client):
    upload(client, HEADER + OAK)
    upload(client, HEADER + OAK.replace("200000", "210000") + ELM)
    client.post("/imports/1/accept")
    client.post("/imports/2/accept")
    assert client.get("/homes/2").status_code == 404
    assert client.get("/homes/3").status_code == 200
