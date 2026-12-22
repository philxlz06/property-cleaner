# Property Data Cleaner

An operations manager at a property company uploads a messy CSV from five sources.
The app cleans it, combines duplicates, asks a person about what it can't settle,
and exports data people can trust. The manager is not an engineer.

## Commands
- Tests: `uv run pytest -q`. They must pass before you say you're done.
- Run: `uv run uvicorn app.main:app --reload`

## How the code fits together
- `read_csv.py` -> `pipeline.py` -> (`clean.py`, `validate.py`, `dedupe.py`)
- Those files are finished and tested. They never import FastAPI or the database.
  Do not change them. If one seems wrong, stop and tell me.
- `db.py` connects to Postgres (Neon) in production and SQLite locally.
- `main.py` holds the routes. Pages are Jinja templates styled with Pico.css.

## Rules that must stay true
- Nothing is changed or removed silently. Every change is saved in `audit_log`
  with: field, old, new, reason, who (`system` or `manager`), when.
- Original rows are saved exactly as they arrived and never edited.
- Homes are matched by address + unit + city + state. Never by the incoming `id`.
- An uploaded file is only a preview until the manager accepts it. A preview or
  discarded import must never affect accepted data.
- Levels: "must decide" is held back from the ready download; in the full download,
  undecided numbers are blank. "incomplete" is exported with a warning. "good" is exported.
- Review decisions: "approved" = use the suggested value, or leave it blank if there is no
  suggestion. "edited" = the manager typed a different value. "rejected" = leave the whole
  home out of both downloads.
- A value a person chose is never overwritten by a later import.
- ARV, repair and rent are estimates. Always label them "estimate" on screen.

## Style
- Server-rendered HTML forms. No React, no build step, no JavaScript unless asked.
- Plain words on screen: "Two sources disagree on the price", not "conflict: list_price".
- Must work on a phone: no sideways scrolling of the page.
- Small functions, clear names, comments only for why. Don't add features I didn't ask for.
- Never put secrets in code. The only one is `DATABASE_URL`.
- Do one task at a time, and don't commit. I review and commit.
