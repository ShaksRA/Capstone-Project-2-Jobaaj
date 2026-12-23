# DESIGN NOTES - use these headings exactly

## 1. Discovery
**Track:** Freelancer. A front desk I would build for a client such as Maple Tutors.

**Users:** the owner and one or two staff of a very small service business (a tutoring
centre, a cafe, a vet). They already get customer messages in several places and read
them one by one.

**The one problem:** a short customer note ("needs a receipt", "wants to cancel next
week") has to be read, understood and answered by hand, and the owner cannot see at a
glance what customers keep asking for.

**Why this beats the free alternatives:** a shared Gmail inbox or a Google Sheet is free,
but neither gives each business its own login with an owner/staff difference, neither
sorts messages by type, and neither drafts a reply. Tidy Desk keeps one list per
business, hides private codes from staff, and drafts the reply. This is my reasoning from
the brief and the data; I did not run a market survey.

## 2. Name and brand
**Name:** Tidy Desk.
**Colours:** deep green `#1F6F5C` (trust, calm) and amber `#F2A33A` (attention: owner badge, buttons, the assistant).
**Tone of voice:** calm, plain and helpful, short sentences, no jargon.

## 3. Architecture
**Screens**
- Log in `/login` (shows demo users, local only)
- Inbox `/records`: search, filter by type, owner can add a message
- Message `/records/<id>`: detail and assistant (summary + draft reply)
- Overview `/overview`: owners only

**Data tables (SQLite, loaded from tenants.json)**
- `tenants(tenant, name)`
- `users(email, tenant, role)` role is `owner` or `staff`
- `records(id, tenant, customer, note, private_code)`, 24 rows (12 per tenant)

**Login and roles:** email plus a shared demo password (local testing only). The session
cookie holds only the email. Tenant and role are looked up from `users` on every request.
Owner: sees private codes, can search by code, can add messages, sees Overview.
Staff: no private codes in any response, cannot add messages, Overview returns 403.
All forms carry a CSRF token.

**The AI feature:** on a message page, "Summarise and draft reply" returns a type, a
one-line summary and a draft reply. Stand-in by default, Claude Haiku 5.5 if a key is set.

## 4. How data is kept separate
Rule: the tenant comes from the logged-in user's row in the database, never from the URL,
form, header or cookie, and every query on `records` contains `WHERE tenant = ?` bound
to that tenant.

```python
# list / search (app.py, own_records)
"SELECT id, customer, note, private_code FROM records "
f"WHERE tenant = ? AND ({where}) ORDER BY CAST(substr(id, 3) AS INTEGER)",
(current_tenant(), *args)

# one record (app.py, own_record): another tenant's id gives 404
"SELECT id, customer, note, private_code FROM records WHERE tenant = ? AND id = ?",
(current_tenant(), rec_id)
```

`current_tenant()` is `g.user["tenant"]`, and `g.user` is loaded from the `users` table in
`load_user()`. New records take the tenant from the same place, so a forged `tenant` form
field is ignored. Staff are also kept from searching by private code, so codes cannot be
discovered by guessing. `leak_test.py` checks all of this (see `leak_test_log.txt`).

## 5. The AI layer
**What it does:** classifies a note into one of 7 types, writes a one-line summary and a
polite draft reply. The user must check the draft before sending.
**Provider:** none by default (stand-in keyword rules, labelled on screen). Optional live
mode uses Claude Haiku 5.5 (`claude-haiku-5-5`) with a key from the environment. Only the
note text is sent, never the customer label or private code. The live mode was not run.
**Cost per use (estimate):** about 150 input tokens (system prompt about 70 tokens by
characters / 4, plus a short note, plus margin) and 100 output tokens (about 45 tokens for a typical JSON answer, doubled for margin).
Price from Anthropic's Claude Haiku 5.5 page (anthropic.com/claude/haiku), read 11 Dec 2026:
$0.10 per million input tokens and $0.50 per million output tokens for prompts up to 100K tokens.
150 x $0.10 / 1,000,000 = $0.000015; 100 x $0.50 / 1,000,000 = $0.000050; total about **$0.000065 per use**
(roughly 15,000 uses per US$1). The stand-in costs nothing.
**10-case test set:** `ai_test.py` holds 10 inputs with the expected type written by hand
before running. It runs each through the feature and writes `ai_test_set.csv`
(expected, actual, match). Result with the stand-in: 9 of 10 correct. The miss is
"Please push my 4pm lesson to Friday." (no keyword for "push"), which returned `other`.

## 6. Limits
**Not built:** real passwords or password reset (one shared demo password); HTTPS; rate
limiting or lockout; editing or deleting messages; audit log; email or WhatsApp intake;
the live Claude call has not been run; the stand-in only knows keywords, so it misses
rephrasings and other languages; the app has not been tested on Neon or any server
database.
**What could break:** if a future query forgets `WHERE tenant = ?` the leak test would
catch it only for the routes it knows, so new routes need new leak tests; the shared demo
password must never be used in production; SQLite allows one writer at a time; a live model
could return bad JSON (the code falls back to the stand-in) or a poor draft; the cost figure
is an estimate and the price can change.
