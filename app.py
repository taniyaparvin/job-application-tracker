import os
import sqlite3
from datetime import date

from flask import Flask, g, jsonify, request

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "jobs.db")
STATUSES = ["Wishlist", "Applied", "Interview", "Offer", "Rejected"]

# Serve the frontend from the "public" folder
app = Flask(__name__, static_folder="public", static_url_path="")


# ---------- database (built-in sqlite3, no extra packages) ----------

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company TEXT NOT NULL,
            role TEXT NOT NULL,
            link TEXT DEFAULT '',
            status TEXT DEFAULT 'Applied',
            date_applied TEXT,
            notes TEXT DEFAULT ''
        )"""
    )
    conn.commit()
    conn.close()


init_db()


# ---------- helpers ----------

def to_dict(row):
    # Keys match what public/app.js expects ("_id", "dateApplied")
    return {
        "_id": str(row["id"]),
        "company": row["company"],
        "role": row["role"],
        "link": row["link"],
        "status": row["status"],
        "dateApplied": row["date_applied"],
        "notes": row["notes"],
    }


def clean(data):
    """Validate the JSON body. Returns (values, error)."""
    company = (data.get("company") or "").strip()
    role = (data.get("role") or "").strip()
    if not company or not role:
        return None, "Company and role are required"

    status = data.get("status") or "Applied"
    if status not in STATUSES:
        return None, "Invalid status"

    date_text = (data.get("dateApplied") or "")[:10]
    if date_text:
        try:
            date_text = date.fromisoformat(date_text).isoformat()
        except ValueError:
            return None, "Invalid date"
    else:
        date_text = None

    link = (data.get("link") or "").strip()
    notes = (data.get("notes") or "").strip()
    return (company, role, link, status, date_text, notes), None


# ---------- routes ----------

@app.route("/")
def index():
    return app.send_static_file("index.html")


# GET /api/applications?status=&search=
@app.route("/api/applications", methods=["GET"])
def list_applications():
    sql = "SELECT * FROM applications WHERE 1=1"
    params = []

    status = request.args.get("status")
    if status:
        sql += " AND status = ?"
        params.append(status)

    search = request.args.get("search")
    if search:
        safe = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        sql += " AND company LIKE ? ESCAPE '\\'"
        params.append(f"%{safe}%")

    sql += " ORDER BY date_applied DESC, id DESC"
    rows = get_db().execute(sql, params).fetchall()
    return jsonify([to_dict(r) for r in rows])


# GET /api/applications/stats
@app.route("/api/applications/stats", methods=["GET"])
def stats():
    result = {"total": 0, **{s: 0 for s in STATUSES}}
    rows = get_db().execute(
        "SELECT status, COUNT(*) AS n FROM applications GROUP BY status"
    ).fetchall()
    for row in rows:
        result[row["status"]] = row["n"]
        result["total"] += row["n"]
    return jsonify(result)


# POST /api/applications
@app.route("/api/applications", methods=["POST"])
def add_application():
    values, error = clean(request.get_json(silent=True) or {})
    if error:
        return jsonify({"error": error}), 400
    company, role, link, status, date_text, notes = values
    date_text = date_text or date.today().isoformat()

    db = get_db()
    cur = db.execute(
        "INSERT INTO applications (company, role, link, status, date_applied, notes) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (company, role, link, status, date_text, notes),
    )
    db.commit()
    row = db.execute("SELECT * FROM applications WHERE id = ?", (cur.lastrowid,)).fetchone()
    return jsonify(to_dict(row)), 201


# PUT /api/applications/<id>
@app.route("/api/applications/<int:app_id>", methods=["PUT"])
def update_application(app_id):
    db = get_db()
    if db.execute("SELECT id FROM applications WHERE id = ?", (app_id,)).fetchone() is None:
        return jsonify({"error": "Not found"}), 404

    values, error = clean(request.get_json(silent=True) or {})
    if error:
        return jsonify({"error": error}), 400
    company, role, link, status, date_text, notes = values

    db.execute(
        "UPDATE applications SET company = ?, role = ?, link = ?, status = ?, "
        "date_applied = COALESCE(?, date_applied), notes = ? WHERE id = ?",
        (company, role, link, status, date_text, notes, app_id),
    )
    db.commit()
    row = db.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
    return jsonify(to_dict(row))


# DELETE /api/applications/<id>
@app.route("/api/applications/<int:app_id>", methods=["DELETE"])
def delete_application(app_id):
    db = get_db()
    cur = db.execute("DELETE FROM applications WHERE id = ?", (app_id,))
    db.commit()
    if cur.rowcount == 0:
        return jsonify({"error": "Not found"}), 404
    return "", 204


if __name__ == "__main__":
    app.run(debug=True)
