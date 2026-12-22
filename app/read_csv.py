"""Turns an uploaded file into rows, or explains in plain words why it can't."""
import csv
import io
from collections import Counter
from dataclasses import dataclass

REQUIRED = ["address", "city", "state"]  # without these we can't match homes
MAX_ROWS = 20_000
# Other names people use for the same column.
OTHER_NAMES = {
    "street_address": "address", "property_address": "address",
    "zip_code": "zip", "zipcode": "zip", "postal_code": "zip",
    "bedrooms": "beds", "bathrooms": "baths",
    "sq_ft": "sqft", "square_feet": "sqft", "square_footage": "sqft",
    "price": "list_price", "asking_price": "list_price",
    "type": "property_type", "list_date": "listed_date", "date_listed": "listed_date",
    "arv": "arv_estimate", "repairs": "repair_estimate", "rent": "rent_estimate_monthly",
}


class BadFile(ValueError):
    """The whole file can't be used. The message is shown to the manager."""


@dataclass
class CsvFile:
    rows: list[dict]
    unreadable: list[str]  # lines we couldn't use, each with a reason


def read_csv(data: bytes) -> CsvFile:
    lines = parse(decode(data))
    if not lines:
        raise BadFile("This file is empty.")

    (_, header), *body = lines
    columns = [column_name(cell) for cell in header]
    check_columns(columns)

    rows, unreadable = [], []
    for line_number, cells in body:
        while len(cells) > len(columns) and not cells[-1].strip():
            cells = cells[:-1]  # extra commas at the end are harmless
        if len(cells) != len(columns):
            # Often an unquoted comma, like 144,000. Every value after it has
            # shifted one column over, so none of them can be trusted.
            unreadable.append(
                f"Line {line_number} has {len(cells)} values, but the header has {len(columns)}."
            )
            continue
        rows.append({"line": line_number, **dict(zip(columns, cells))})

    if not rows:
        raise BadFile("This file has column names but no rows we can read.")
    if len(rows) > MAX_ROWS:
        raise BadFile(f"This file has {len(rows):,} rows. The limit is {MAX_ROWS:,}.")
    give_every_row_an_id(rows)
    return CsvFile(rows, unreadable)


def decode(data: bytes) -> str:
    if data.startswith(b"PK"):
        raise BadFile("This looks like an Excel file. Save it as CSV and upload that.")
    if b"\0" in data:
        raise BadFile("This doesn't look like a CSV file.")
    try:
        return data.decode("utf-8-sig")  # also removes the hidden mark Excel adds
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")  # older Excel files


def parse(text: str) -> list[tuple[int, list[str]]]:
    """Split into (line number, cells), skipping blank lines."""
    first_line = text.lstrip().split("\n", 1)[0]
    separator = max(",;\t|", key=first_line.count)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=separator)
    try:
        return [(reader.line_num, cells) for cells in reader if any(c.strip() for c in cells)]
    except csv.Error as error:
        raise BadFile(f"Line {reader.line_num} can't be read: {error}.") from error


def column_name(text: str) -> str:
    name = "_".join(text.strip().lower().replace("-", " ").replace("_", " ").split())
    return OTHER_NAMES.get(name, name)


def check_columns(columns: list[str]) -> None:
    missing = [name for name in REQUIRED if name not in columns]
    if missing:
        raise BadFile(f"This file is missing a column we need: {', '.join(missing)}.")
    repeated = [name for name, n in Counter(columns).items() if n > 1 and name]
    if repeated:
        raise BadFile(f"This file has more than one column for: {', '.join(repeated)}.")


def give_every_row_an_id(rows: list[dict]) -> None:
    """History is tracked by record_id, so replace missing or repeated ones."""
    seen = set()
    for row in rows:
        record_id = " ".join((row.get("record_id") or "").split())
        line = row.pop("line")
        if not record_id or record_id in seen:
            record_id = f"Line {line}"
        seen.add(record_id)
        row["record_id"] = record_id
