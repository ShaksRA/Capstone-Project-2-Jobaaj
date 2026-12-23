# Tidy Desk

A small multi-tenant front desk for service businesses. Each business (tenant) logs in
and sees only its own customer messages, sorted by type, with an assistant that
summarises a message and drafts a reply.

Demo data: `tenants.json` (Maple Tutors = tenant A, Northwind Cafe = tenant B,
12 records each). Local database: SQLite. No outside accounts, no keys, no card.

## Run it

```bash
pip install -r requirements.txt        # Flask only
python load_data.py                    # builds app.db from tenants.json (24 records)
python app.py                          # http://127.0.0.1:5000
```

Log in with any user in `tenants.json`, for example `owner@a.example.com` or
`staff@b.example.com`. For local testing everyone uses the demo password `demo1234`.
It is not a real password. Do not reuse it anywhere.

| Role  | Can do |
|-------|--------|
| owner | Inbox with private codes, search by code, add a message, Overview page |
| staff | Inbox and message pages, assistant. Private codes are never sent to staff. No Overview, cannot add messages (403). |

## Screens

1. **Inbox** `/records`: search and filter your own messages (`screen_1.png`)
2. **Message** `/records/<id>`: detail plus the assistant (`screen_2.png`)
3. **Overview** `/overview`: owners only, counts by type and team (`screen_3.png`)

## The AI feature

`ai.py` classifies a note (complaint, cancel, reschedule, receipt, price list,
opening hours, other) and drafts a reply. By default it is a **stand-in** (keyword
rules, clearly labelled on screen, free). If you set the environment variable
`ANTHROPIC_API_KEY`, it calls `claude-haiku-5-5` instead, sending only the note
text. The live path has not been run, because no key was used while building.
Never put a key in a file.

## Tests

```bash
python leak_test.py              # writes leak_test_log.txt (expect PASS)
python leak_test.py --selfcheck  # breaks the tenant rule on purpose, expect FAIL
python ai_test.py                # writes ai_test_set.csv (10 cases)
```

Both tests use a throw-away copy of the database.

## Files

`app.py` routes and the tenant rule · `ai.py` the AI feature · `load_data.py` loader ·
`templates/`, `static/` screens · `leak_test.py`, `ai_test.py` tests ·
`DESIGN_NOTES.md` design and limits.
