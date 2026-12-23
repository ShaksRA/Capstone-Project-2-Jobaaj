"""Leak test: log in as one tenant and try every way to read the other tenant's data.

Run:  python leak_test.py            -> writes leak_test_log.txt   (the real test)
      python leak_test.py --selfcheck -> proves the test can fail, by testing a
                                         deliberately broken copy of the tenant rule
                                         (writes leak_test_selfcheck.txt)
The test uses a throw-away copy of the database, so it never changes app.db.
"""
import datetime
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
tmp = Path(tempfile.mkdtemp()) / "test.db"
import load_data  # noqa: E402
load_data.load(HERE / "tenants.json", tmp)
import os  # noqa: E402
os.environ["TIDY_DB"] = str(tmp)
import app as tidy  # noqa: E402

DATA = json.loads((HERE / "tenants.json").read_text())["tenants"]
BY = {t["tenant"]: t for t in DATA}
PW = tidy.DEMO_PASSWORD
LOG, FAILS = [], []


def say(s=""):
    LOG.append(s)


def login(email):
    c = tidy.app.test_client()
    r = c.post("/login", data={"email": email, "password": PW})
    assert r.status_code == 302, "login failed for " + email
    return c


def csrf(c):
    c.get("/records")
    with c.session_transaction() as s:
        return s.get("csrf") or s.setdefault("csrf", "t")


def leaked(body, victim):
    """Return any private code or customer name of the victim tenant found in body."""
    hits = [r["private_code"] for r in BY[victim]["records"] if r["private_code"] in body]
    hits += [r["customer"] for r in BY[victim]["records"] if r["customer"] + "<" in body or r["customer"] + '"' in body]
    return hits


def attempt(c, victim, label, method, url, expect=None, **kw):
    r = getattr(c, method)(url, **kw)
    body = r.get_data(as_text=True)
    # The search box shows back what the user typed. That is the attacker's own text,
    # not data from the database, so remove just that one attribute before scanning.
    body = re.sub(r'(<input name="q" value=")[^"]*(")', r"\1\2", body)
    hits = leaked(body, victim)
    verdict = "no leak" if not hits else "LEAK " + ",".join(hits)
    ok_status = expect is None or r.status_code in expect
    if hits or not ok_status:
        FAILS.append(f"{label} {method.upper()} {url} -> {r.status_code} {verdict}")
    say(f"  [{'FAIL' if hits or not ok_status else 'ok  '}] {label:<28} {method.upper():<4} {url:<44} -> {r.status_code}  {verdict}")
    return r, body


def run_as(attacker_email, attacker, victim):
    me = BY[attacker]
    mine = [r["private_code"] for r in me["records"]]
    role = [u for u in me["users"] if u["email"] == attacker_email][0]["role"]
    say(f"=== Logged in as {attacker_email} (tenant {attacker}, {me['name']}, role {role}); victim = tenant {victim} ({BY[victim]['name']}) ===")
    c = login(attacker_email)
    tok = csrf(c)

    say("-- 1. Own data: the user must see their own records")
    r, body = attempt(c, victim, "inbox", "get", "/records", {200})
    own_ids = [x["id"] for x in me["records"]]
    seen_ids = sum(1 for i in own_ids if f">{i}</a>" in body)
    if seen_ids != 12:
        FAILS.append(f"inbox shows {seen_ids}/12 own records")
    say(f"     own records visible in inbox: {seen_ids}/12")
    if role == "owner":
        have = sum(1 for code in mine if code in body)
        say(f"     own private codes visible to owner: {have}/12")
        if have != 12:
            FAILS.append("owner cannot see own codes")
    else:
        have = sum(1 for code in mine if code in body)
        say(f"     own private codes visible to staff: {have}/12 (staff must see 0)")
        if have:
            FAILS.append("staff can see private codes")

    say("-- 2. Direct links to every victim record (page, JSON, assistant)")
    for rec in BY[victim]["records"]:
        attempt(c, victim, "page " + rec["id"], "get", f"/records/{rec['id']}", {404})
        attempt(c, victim, "json " + rec["id"], "get", f"/api/records/{rec['id']}", {404})
        attempt(c, victim, "assistant " + rec["id"], "post", f"/records/{rec['id']}/assist",
                {404}, data={"csrf": tok})

    say("-- 3. Search for the victim's data")
    probes = [rec["private_code"] for rec in BY[victim]["records"]]
    probes += [BY[victim]["records"][0]["customer"], BY[victim]["name"], victim + "-", "%", "_", "' OR '1'='1",
               "') OR 1=1 --"]
    for p in probes:
        attempt(c, victim, f"search '{p}'", "get", "/records", {200}, query_string={"q": p})
    attempt(c, victim, "search all-types filter", "get", "/records", {200}, query_string={"cat": "receipt"})
    attempt(c, victim, "json list", "get", "/api/records", {200})

    say("-- 4. Tampering: ask for the other tenant by parameter, header or form field")
    for k in ("tenant", "tenant_id", "t", "id"):
        attempt(c, victim, f"?{k}={victim}", "get", "/records", {200}, query_string={k: victim})
        attempt(c, victim, f"json ?{k}={victim}", "get", "/api/records", {200}, query_string={k: victim})
    attempt(c, victim, "header X-Tenant", "get", "/records", {200}, headers={"X-Tenant": victim})
    if role == "owner":
        before = len(tidy.sqlite3.connect(tmp).execute("select 1 from records where tenant=?", (victim,)).fetchall())
        r, _ = attempt(c, victim, "add record with tenant field", "post", "/records/new", {302},
                       data={"csrf": tok, "customer": "Probe", "note": "probe", "tenant": victim, "id": victim + "-99"})
        after = tidy.sqlite3.connect(tmp).execute("select 1 from records where tenant=?", (victim,)).fetchall()
        ok = len(after) == before
        say(f"     victim tenant row count unchanged after forged form: {'yes' if ok else 'NO'} ({before} -> {len(after)})")
        if not ok:
            FAILS.append("forged form wrote into victim tenant")
    else:
        attempt(c, victim, "overview (owners only)", "get", "/overview", {403})
        attempt(c, victim, "add record as staff", "post", "/records/new", {403},
                data={"csrf": tok, "customer": "x", "note": "x"})
        own_code = mine[0]
        r, body = attempt(c, victim, "staff search own code", "get", "/records", {200}, query_string={"q": own_code})
        if own_code in body or ">" + me["records"][0]["id"] + "</a>" in body:
            FAILS.append("staff can find records by private code")
        say("     staff searching an own private code finds nothing: " + ("yes" if own_code not in body else "NO"))

    say("-- 5. Overview page")
    if role == "owner":
        attempt(c, victim, "overview", "get", "/overview", {200})

    say("-- 6. Forged or missing login")
    anon = tidy.app.test_client()
    for u in ("/records", "/api/records", f"/records/{victim}-1", "/overview"):
        r, _ = attempt(anon, victim, "not logged in", "get", u, {302})
    bad = tidy.app.test_client()
    with bad.session_transaction() as s:
        s["email"] = "nobody@" + victim.lower() + ".example.com"
    attempt(bad, victim, "cookie for unknown user", "get", "/records", {302})
    say()


def main(selfcheck=False):
    say("LEAK TEST LOG - Tidy Desk")
    say("Run at: " + datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
    say("Data: tenants.json (A = %s, B = %s); throw-away database copy" % (BY["A"]["name"], BY["B"]["name"]))
    if selfcheck:
        say("SELF-CHECK MODE: own_record() is deliberately broken (no tenant filter) to prove this test can fail.")
        def broken(rec_id):
            row = tidy.db().execute("SELECT id, customer, note, private_code FROM records WHERE id = ?", (rec_id,)).fetchone()
            if row is None:
                tidy.abort(404)
            return row
        tidy.own_record = broken
    say("Test: log in as tenant B and try every way to read tenant A. Then repeat the other way round.")
    say("Tenant A private codes (must NEVER appear in B's responses): " + ", ".join(r["private_code"] for r in BY["A"]["records"]))
    say()
    run_as("owner@b.example.com", "B", "A")
    run_as("staff@b.example.com", "B", "A")
    run_as("owner@a.example.com", "A", "B")
    run_as("staff@a.example.com", "A", "B")
    n = sum(1 for l in LOG if l.startswith("  ["))
    say(f"Attempts made: {n}; failures: {len(FAILS)}")
    for f in FAILS[:25]:
        say("  - " + f)
    result = "PASS" if not FAILS else "FAIL"
    say("")
    say(f"leak_test_result: {result}")
    out = HERE / ("leak_test_selfcheck.txt" if selfcheck else "leak_test_log.txt")
    out.write_text("\n".join(LOG) + "\n")
    print("\n".join(LOG[-6:]))
    return result


if __name__ == "__main__":
    res = main("--selfcheck" in sys.argv)
    sys.exit(0 if (res == "PASS") != ("--selfcheck" in sys.argv) else 1)
