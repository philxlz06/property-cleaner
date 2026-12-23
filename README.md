# Property Data Cleaner

For an operations manager at a property company: upload a messy property file, decide what the tool can't, and download data people can trust.

- **Live URL:** https://property-cleaner.onrender.com (free hosting: the first load can take about a minute)
- **Track:** 3, Messy Property Data
- **Video walkthrough:** sent with my submission

## The problem
A property company gets listings from five sources, and they don't agree. The same house shows up several times, cities are spelled differently, and some prices are clearly wrong. Nobody has time to check every row, so nobody trusts the numbers.

## What I built
1. **Upload** a CSV. You get a preview of what arrived, what was fixed and what's still wrong. Nothing counts until you accept it.
2. **Accept or discard.** A bad file never touches the good data.
3. **Review** only what a person has to decide, like two sources disagreeing on a price.
4. **Download** the homes that are ready, or all homes with undecided values left blank.
5. **Open any home** to see its original rows, where each value came from, and every change.

The sample file goes from 187 rows to 120 homes. 107 are ready right away and 13 need a decision.

**Try it:** upload [data/messy-properties.csv](data/messy-properties.csv), click **Accept**, then open **Review**. For a harder file, use [data/nasty.csv](data/nasty.csv). Everyone shares one list, so homes from an earlier upload will still be there.

## Key decisions
- **A false value is worse than a missing one.** A $12 price holds a home back. A missing ZIP only adds a warning.
- **Prices that disagree go to a person.** The tool suggests the newest one but never settles it alone.
- **You don't have to finish the review to get a file.** Undecided values are left blank, so speed never puts a wrong price in the download.

All five are in the [decision log](docs/DECISION_LOG.md).

## Architecture
```
upload -> read_csv.py -> pipeline.py -> store.py -> Postgres -> pages and downloads
                          |- clean.py      fix how values are written
                          |- validate.py   decide which values to believe
                          '- dedupe.py     combine rows that are the same home
```
The cleaning rules don't know about the website or the database, so they can be tested alone.

- **Stack:** Python, FastAPI, SQLAlchemy, server-rendered pages with Jinja and Pico.css
- **Hosting:** Render for the app, Neon for Postgres. $0 a month on free plans at this scale

## Running locally
Needs [uv](https://docs.astral.sh/uv/).
```bash
git clone https://github.com/philxlz06/property-cleaner.git
cd property-cleaner
uv sync
uv run uvicorn app.main:app --reload
```
Open http://localhost:8000. `DATABASE_URL` is optional: without it, the app uses a local SQLite file.

## Tests
```bash
uv run pytest -q
```
They cover the cleaning rules, matching, the review queue, downloads and the web pages. Two sample files are included, both made-up data:
- `data/messy-properties.csv`, checked against the 30 homes in `data/properties.csv`: 390 values, 0 wrong
- `data/nasty.csv`, written by an AI session that never saw my rules

## AI usage
[AI log](docs/AI_LOG.md) and [full AI history](ai-history/).

## Known limitations
- A home already in the system is skipped when a later file has it again. It isn't updated.
- A wrong but believable value on a home with only one source can't be caught.
- Misspelled streets, or "St" and "Saint", stay as two homes.
- If a home arrives with a doubtful price, its rent isn't checked against the price, even after it's corrected.
- There are no logins, so the history says "manager", not who it was.
- Excel drops the first zero of a ZIP if you double-click the CSV. The file itself is right.
