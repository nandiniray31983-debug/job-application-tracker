
from flask import Flask, render_template, request, redirect, url_for, flash, Response
import sqlite3
import os
import csv
import io
from datetime import date

app = Flask(
    __name__,
    template_folder=".",
    static_folder=".",
    static_url_path=""
)
app.secret_key = "job_tracker_secret_key"

DB_FOLDER = "database"
DB_PATH = os.path.join(DB_FOLDER, "applications.db")

os.makedirs(DB_FOLDER, exist_ok=True)

STATUSES = [
    "Applied",
    "Under Review",
    "Interview",
    "Selected",
    "Rejected"
]


# Database connection
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# Create database table
def init_db():
    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company TEXT NOT NULL,
            role TEXT NOT NULL,
            location TEXT,
            job_type TEXT,
            applied_date TEXT,
            status TEXT DEFAULT 'Applied',
            interview_date TEXT,
            follow_up_date TEXT,
            job_link TEXT,
            notes TEXT
        )
    """)

    conn.commit()
    conn.close()


# Dashboard
@app.route("/")
def index():
    conn = get_db()

    applications = conn.execute("""
        SELECT * FROM applications
        ORDER BY id DESC
    """).fetchall()

    total = conn.execute(
        "SELECT COUNT(*) FROM applications"
    ).fetchone()[0]

    stats = {}
    for status in STATUSES:
        stats[status] = conn.execute(
            "SELECT COUNT(*) FROM applications WHERE status = ?",
            (status,)
        ).fetchone()[0]

    interview_scheduled = conn.execute(
        "SELECT COUNT(*) FROM applications WHERE status = 'Interview'"
    ).fetchone()[0]
    success_rate = round((stats["Selected"] / total * 100), 1) if total else 0

    today = date.today().isoformat()

    reminders = conn.execute("""
        SELECT * FROM applications
        WHERE follow_up_date IS NOT NULL
        AND follow_up_date <= ?
        AND status NOT IN ('Selected', 'Rejected')
        ORDER BY follow_up_date ASC
    """, (today,)).fetchall()

    conn.close()

    return render_template(
        "index.html",
        applications=applications,
        total=total,
        stats=stats,
        interview_scheduled=interview_scheduled,
        success_rate=success_rate,
        reminders=reminders,
        today=today
    )


# Add application
@app.route("/add", methods=["GET", "POST"])
def add_application():

    if request.method == "POST":

        data = (
            request.form["company"].strip(),
            request.form["role"].strip(),
            request.form.get("location", "").strip(),
            request.form.get("job_type", ""),
            request.form.get("applied_date", ""),
            request.form.get("status", "Applied"),
            request.form.get("interview_date", ""),
            request.form.get("follow_up_date", ""),
            request.form.get("job_link", "").strip(),
            request.form.get("notes", "").strip()
        )

        if not data[0] or not data[1]:
            flash("Company and job role are required.", "danger")
            return redirect(url_for("add_application"))

        if data[5] not in STATUSES:
            flash("Invalid application status.", "danger")
            return redirect(url_for("add_application"))

        conn = get_db()

        conn.execute("""
            INSERT INTO applications
            (company, role, location, job_type, applied_date,
             status, interview_date, follow_up_date, job_link, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, data)

        conn.commit()
        conn.close()

        flash("Application added successfully!", "success")
        return redirect(url_for("index"))

    return render_template(
        "application_form.html",
        application=None,
        statuses=STATUSES
    )


# Edit application
@app.route("/edit/<int:id>", methods=["GET", "POST"])
def edit_application(id):

    conn = get_db()

    application = conn.execute(
        "SELECT * FROM applications WHERE id = ?", (id,)
    ).fetchone()

    if application is None:
        conn.close()
        flash("Application not found.", "danger")
        return redirect(url_for("index"))

    if request.method == "POST":

        company = request.form["company"].strip()
        role = request.form["role"].strip()
        status = request.form.get("status", "Applied")

        if not company or not role or status not in STATUSES:
            conn.close()
            flash("Please enter valid application details.", "danger")
            return redirect(url_for("edit_application", id=id))

        conn.execute("""
            UPDATE applications SET
            company = ?,
            role = ?,
            location = ?,
            job_type = ?,
            applied_date = ?,
            status = ?,
            interview_date = ?,
            follow_up_date = ?,
            job_link = ?,
            notes = ?
            WHERE id = ?
        """, (
            company,
            role,
            request.form.get("location", "").strip(),
            request.form.get("job_type", ""),
            request.form.get("applied_date", ""),
            status,
            request.form.get("interview_date", ""),
            request.form.get("follow_up_date", ""),
            request.form.get("job_link", "").strip(),
            request.form.get("notes", "").strip(),
            id
        ))

        conn.commit()
        conn.close()

        flash("Application updated successfully!", "success")
        return redirect(url_for("index"))

    conn.close()

    return render_template(
        "application_form.html",
        application=application,
        statuses=STATUSES
    )


# Delete application
@app.route("/delete/<int:id>", methods=["POST"])
def delete_application(id):

    conn = get_db()

    conn.execute(
        "DELETE FROM applications WHERE id = ?", (id,)
    )

    conn.commit()
    conn.close()

    flash("Application deleted successfully!", "success")
    return redirect(url_for("index"))


# Kanban board
@app.route("/kanban")
def kanban():
    init_db()
    conn = get_db()
    applications = conn.execute(
        "SELECT * FROM applications ORDER BY id DESC"
    ).fetchall()
    conn.close()
    grouped = {status: [] for status in STATUSES}
    for application in applications:
        if application["status"] in grouped:
            grouped[application["status"]].append(application)
    return render_template("kanban.html", grouped=grouped, statuses=STATUSES)


@app.route("/applications/<int:id>/status", methods=["POST"])
def update_application_status(id):
    status = request.form.get("status") or (request.get_json(silent=True) or {}).get("status")
    if status not in STATUSES:
        return ("Invalid status", 400)

    conn = get_db()
    conn.execute(
        "UPDATE applications SET status = ? WHERE id = ?",
        (status, id)
    )
    conn.commit()
    conn.close()

    if request.is_json:
        return {"success": True}
    flash("Application status updated.", "success")
    return redirect(url_for("kanban"))


# Interview calendar
@app.route("/calendar")
def interview_calendar():
    init_db()
    conn = get_db()
    interviews = conn.execute("""
        SELECT * FROM applications
        WHERE interview_date IS NOT NULL AND interview_date != ''
        ORDER BY interview_date ASC
    """).fetchall()
    reminders = conn.execute("""
        SELECT * FROM applications
        WHERE follow_up_date IS NOT NULL AND follow_up_date != ''
        ORDER BY follow_up_date ASC
    """).fetchall()
    conn.close()
    return render_template(
        "calendar.html",
        interviews=interviews,
        reminders=reminders,
        today=date.today().isoformat()
    )


# Analytics
@app.route("/analytics")
def analytics():
    init_db()
    conn = get_db()
    total = conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
    stats = {}
    for status in STATUSES:
        stats[status] = conn.execute(
            "SELECT COUNT(*) FROM applications WHERE status = ?",
            (status,)
        ).fetchone()[0]

    monthly_rows = conn.execute("""
        SELECT substr(applied_date, 1, 7) AS month, COUNT(*) AS count
        FROM applications
        WHERE applied_date IS NOT NULL AND applied_date != ''
        GROUP BY month
        ORDER BY month DESC
        LIMIT 12
    """).fetchall()
    monthly = list(reversed(monthly_rows))

    company_rows = conn.execute("""
        SELECT company, COUNT(*) AS count
        FROM applications
        GROUP BY company
        ORDER BY count DESC
        LIMIT 8
    """).fetchall()

    selected = stats["Selected"]
    interview = stats["Interview"]
    conversion = round((interview / total * 100), 1) if total else 0
    success_rate = round((selected / total * 100), 1) if total else 0
    conn.close()

    return render_template(
        "analytics.html",
        total=total,
        stats=stats,
        monthly=monthly,
        companies=company_rows,
        conversion=conversion,
        success_rate=success_rate
    )


# Reminders
@app.route("/reminders")
def reminders():
    init_db()
    conn = get_db()
    items = conn.execute("""
        SELECT * FROM applications
        WHERE follow_up_date IS NOT NULL AND follow_up_date != ''
        ORDER BY follow_up_date ASC
    """).fetchall()
    conn.close()
    return render_template(
        "reminders.html",
        reminders=items,
        today=date.today().isoformat()
    )


# CSV export
@app.route("/export")
def export_applications():
    init_db()
    conn = get_db()
    applications = conn.execute(
        "SELECT * FROM applications ORDER BY id DESC"
    ).fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Company", "Role", "Location", "Job Type", "Applied Date",
        "Status", "Interview Date", "Follow-up Date", "Job Link", "Notes"
    ])
    for item in applications:
        writer.writerow([
            item["company"], item["role"], item["location"], item["job_type"],
            item["applied_date"], item["status"], item["interview_date"],
            item["follow_up_date"], item["job_link"], item["notes"]
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=applications.csv"}
    )


# Settings
@app.route("/settings")
def settings():
    return render_template("settings.html")


init_db()


if __name__ == "__main__":
    app.run(debug=True)
