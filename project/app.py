"""Tidy Desk - a small multi-tenant front desk (Flask + SQLite).

DATA SEPARATION IN ONE PLACE
  * The tenant of the logged-in person is looked up from the `users` table on every
    request (current_tenant()). It is never read from the URL, a form, or the cookie.
  * Every query on `records` goes through own_records() / own_record(), which always
    contain `WHERE tenant = ?` bound to current_tenant().
"""
import os
import re
import secrets
import sqlite3
from collections import Counter
from functools import wraps
from pathlib import Path

from flask import (Flask, abort, g, jsonify, redirect, render_template, request,
                   session, url_for)

import ai

HERE = Path(__file__).parent
DEMO_PASSWORD = "demo1234"  # local testing only. Not a real password.

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["DB_PATH"] = os.environ.get("TIDY_DB", str(HERE / "app.db"))
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


# ---------------------------------------------------------------- database
def db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DB_PATH"])
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    con = g.pop("db", None)
    if con is not None:
        con.close()


# ---------------------------------------------------------------- tenant rule
@app.before_request
def load_user():
    """Who is logged in? Tenant and role come from the database, not the cookie."""
    g.user = None
    email = session.get("email")
    if email:
        g.user = db().execute(
            "SELECT u.email, u.tenant, u.role, t.name AS tenant_name "
            "FROM users u JOIN tenants t ON t.tenant = u.tenant WHERE u.email = ?",
            (email,)).fetchone()
        if g.user is None:
            session.clear()


def current_tenant():
    return g.user["tenant"]


def own_records(where="1=1", args=()):
    """All records of the logged-in tenant, optionally narrowed. THE tenant rule."""
    return db().execute(
        "SELECT id, customer, note, private_code FROM records "
        f"WHERE tenant = ? AND ({where}) ORDER BY CAST(substr(id, 3) AS INTEGER)",
        (current_tenant(), *args)).fetchall()


def own_record(rec_id):
    """One record by id, but only if it belongs to the logged-in tenant, else 404."""
    row = db().execute(
        "SELECT id, customer, note, private_code FROM records WHERE tenant = ? AND id = ?",
        (current_tenant(), rec_id)).fetchone()
    if row is None:
        abort(404)
    return row


# ---------------------------------------------------------------- guards
def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if g.user is None:
            return redirect(url_for("login"))
        return fn(*a, **kw)
    return wrapper


def owner_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*a, **kw):
        if g.user["role"] != "owner":
            abort(403)
        return fn(*a, **kw)
    return wrapper


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


@app.before_request
def check_csrf():
    if request.method == "POST" and request.endpoint != "login":
        if not secrets.compare_digest(request.form.get("csrf", ""), session.get("csrf", "x")):
            abort(400)


app.jinja_env.globals["csrf_token"] = csrf_token


def present(row):
    """Shape a record for output. Staff never receive the private code at all."""
    d = {"id": row["id"], "customer": row["customer"], "note": row["note"],
         "category": ai.classify(row["note"])}
    d["category_label"] = ai.LABELS[d["category"]]
    if g.user["role"] == "owner":
        d["private_code"] = row["private_code"]
    return d


# ---------------------------------------------------------------- routes
@app.route("/")
def home():
    return redirect(url_for("inbox") if g.user else url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = db().execute("SELECT email FROM users WHERE email = ?", (email,)).fetchone()
        if user and secrets.compare_digest(password, DEMO_PASSWORD):
            session.clear()
            session["email"] = user["email"]
            return redirect(url_for("inbox"))
        error = "Email or password not recognised."
    users = db().execute(
        "SELECT u.email, u.role, t.name FROM users u JOIN tenants t USING(tenant) ORDER BY u.email"
    ).fetchall()
    return render_template("login.html", error=error, users=users, demo_password=DEMO_PASSWORD)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/records")
@login_required
def inbox():
    q = request.args.get("q", "").strip()
    cat = request.args.get("cat", "")
    like = f"%{q}%"
    if q:
        fields = ["customer", "note", "id"]
        if g.user["role"] == "owner":
            fields.append("private_code")  # staff cannot see codes, so they cannot search them
        where = " OR ".join(f"{f} LIKE ?" for f in fields)
        rows = own_records(where, [like] * len(fields))
    else:
        rows = own_records()
    recs = [present(r) for r in rows]
    if cat:
        recs = [r for r in recs if r["category"] == cat]
    return render_template("inbox.html", recs=recs, q=q, cat=cat, cats=ai.LABELS)


@app.route("/records/<rec_id>")
@login_required
def detail(rec_id):
    rec = present(own_record(rec_id))
    return render_template("detail.html", rec=rec, result=None)


@app.route("/records/<rec_id>/assist", methods=["POST"])
@login_required
def assist(rec_id):
    row = own_record(rec_id)
    result = ai.assist(row["note"])  # only the note text is passed on
    return render_template("detail.html", rec=present(row), result=result)


@app.route("/records/new", methods=["POST"])
@owner_required
def new_record():
    customer = re.sub(r"\s+", " ", request.form.get("customer", "")).strip()[:60]
    note = re.sub(r"\s+", " ", request.form.get("note", "")).strip()[:300]
    if not customer or not note:
        abort(400)
    tenant = current_tenant()
    n = db().execute("SELECT COUNT(*) FROM records WHERE tenant = ?", (tenant,)).fetchone()[0]
    rec_id = f"{tenant}-{n + 1}"
    code = f"{tenant}-" + secrets.token_hex(3).upper()
    db().execute("INSERT INTO records VALUES (?,?,?,?,?)", (rec_id, tenant, customer, note, code))
    db().commit()
    return redirect(url_for("detail", rec_id=rec_id))


@app.route("/overview")
@owner_required
def overview():
    recs = [present(r) for r in own_records()]
    counts = Counter(r["category"] for r in recs)
    rows = [(ai.LABELS[c], counts[c]) for c in ai.LABELS if counts[c]]
    team = db().execute("SELECT email, role FROM users WHERE tenant = ? ORDER BY role ASC, email",
                        (current_tenant(),)).fetchall()
    top = max(rows, key=lambda x: x[1]) if rows else None
    return render_template("overview.html", rows=rows, total=len(recs), team=team, top=top)


@app.route("/api/records")
@login_required
def api_records():
    return jsonify([present(r) for r in own_records()])


@app.route("/api/records/<rec_id>")
@login_required
def api_record(rec_id):
    return jsonify(present(own_record(rec_id)))


@app.errorhandler(403)
def forbidden(_e):
    return render_template("error.html", code=403, msg="Owners only."), 403


@app.errorhandler(404)
def missing(_e):
    return render_template("error.html", code=404, msg="Not found."), 404


if __name__ == "__main__":
    if not Path(app.config["DB_PATH"]).exists():
        import load_data
        load_data.load()
    app.run(debug=False, port=5000)
