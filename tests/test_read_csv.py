from datetime import date
from pathlib import Path

import pytest

from app.pipeline import run
from app.read_csv import BadFile, read_csv

DATA = Path(__file__).parent.parent / "data"


def test_sample_file():
    file = read_csv((DATA / "messy-properties.csv").read_bytes())
    assert len(file.rows) == 187
    assert file.unreadable == []
    assert file.rows[0]["record_id"] == "R0001"
    assert len(run(file.rows, date(2026, 12, 22)).homes) == 120


def test_other_column_names_are_understood():
    [row] = read_csv(b"Street Address,City,State,Zip Code,Price\n1 Oak St,Dallas,TX,75236,$150000\n").rows
    assert (row["address"], row["zip"], row["list_price"]) == ("1 Oak St", "75236", "$150000")


@pytest.mark.parametrize("data", [
    b"\xef\xbb\xbfaddress,city,state\n1 Oak St,Dallas,TX\n",  # hidden mark from Excel
    b"address;city;state\r\n1 Oak St;Dallas;TX\r\n",
    b"address\tcity\tstate\n1 Oak St\tDallas\tTX\n",
    b"address,city,state\n\n1 Oak St,Dallas,TX,,\n,,\n",      # blank lines, extra commas
])
def test_different_kinds_of_csv(data):
    [row] = read_csv(data).rows
    assert (row["address"], row["city"], row["state"]) == ("1 Oak St", "Dallas", "TX")


def test_line_with_an_extra_comma_is_reported_not_guessed():
    file = read_csv(b"address,city,state,list_price\n1 Oak St,Dallas,TX,144,000\n2 Elm St,Dallas,TX,150000\n")
    assert len(file.rows) == 1
    assert file.unreadable == ["Line 2 has 5 values, but the header has 4."]


def test_missing_and_repeated_ids_are_replaced():
    file = read_csv(b"record_id,address,city,state\nR1,1 Oak St,Dallas,TX\nR1,2 Oak St,Dallas,TX\n,3 Oak St,Dallas,TX\n")
    assert [row["record_id"] for row in file.rows] == ["R1", "Line 3", "Line 4"]


@pytest.mark.parametrize("data, words", [
    (b"", "empty"),
    (b"address,city,state\n", "no rows"),
    (b"name,phone\nSam,555\n", "missing a column"),
    (b"address,city,state,price,list_price\n1 Oak St,Dallas,TX,1,2\n", "more than one"),
    (b"PK\x03\x04", "Excel"),
    (b"\x89PNG\x00\x00", "CSV"),
])
def test_unusable_files_get_a_clear_message(data, words):
    with pytest.raises(BadFile, match=words):
        read_csv(data)
