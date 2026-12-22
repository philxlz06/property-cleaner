"""Small files and shortcuts shared by the web tests."""
import csv
import io
from pathlib import Path

from sqlalchemy import func, select

SAMPLE = (Path(__file__).parent.parent / "data" / "messy-properties.csv").read_bytes()
HEADER = "record_id,address,city,state,zip,beds,baths,sqft,list_price,source\n"
OAK = "A1,1 Oak St,Dallas,TX,75201,4,1.5,1500,200000,Partner Feed\n"
ELM = "A2,2 Elm St,Dallas,TX,75201,3,2,1400,190000,Partner Feed\n"


def upload(client, data, name="homes.csv"):
    data = data.encode() if isinstance(data, str) else data
    return client.post("/imports", files={"file": (name, data, "text/csv")})


def count(db, table, *where):
    db.rollback()  # see what the website saved since the last look
    return db.scalar(select(func.count()).select_from(table).where(*where))


def download(client, name):
    page = client.get(f"/download/{name}")
    assert page.status_code == 200
    return list(csv.DictReader(io.StringIO(page.content.decode("utf-8-sig"))))
