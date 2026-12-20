import os
import sqlite3
import requests

from functools import wraps
from flask import (
    Flask, render_template, request, jsonify,
    redirect, url_for, session
)
from dotenv import load_dotenv
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY")

if not app.secret_key:
    raise RuntimeError("SECRET_KEY is missing. Set it in Render Environment Variables.")

DB = "database/lta_users.db"
ROLES = ("Admin", "Teacher", "Student", "Parent")


def get_db():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    return db


def login_required(role=None):
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("login"))

            if role and session.get("role") != role:
                return "Access denied", 403

            return func(*args, **kwargs)
        return wrapper
    return decorator


@app.route("/")
def home():
    if "user_id" not in session:
        return redirect(url_for("login"))
    return render_template("index.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    error = ""

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE username=? AND active=1",
            (username,)
        ).fetchone()
        db.close()

        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["full_name"] = user["full_name"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            return redirect(url_for("home"))

        error = "Username ykn password sirrii miti."

    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/admin")
@login_required("Admin")
def admin():
    db = get_db()
    users = db.execute(
        """SELECT id, full_name, username, role, active
        FROM users ORDER BY id DESC"""
    ).fetchall()
    db.close()

    return render_template("admin.html", users=users)


@app.route("/admin/create-user", methods=["POST"])
@login_required("Admin")
def create_user():
    name = request.form.get("full_name", "").strip()
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    role = request.form.get("role", "")

    if not name or not username or not password or role not in ROLES:
        return "Odeeffannoo guutuu galchi.", 400

    db = get_db()

    try:
        db.execute(
            """INSERT INTO users
            (full_name, username, password_hash, role)
            VALUES (?, ?, ?, ?)""",
            (name, username, generate_password_hash(password), role)
        )
        db.commit()
    except sqlite3.IntegrityError:
        db.close()
        return "Username kun duraan jira.", 400

    db.close()
    return redirect(url_for("admin"))


@app.route("/admin/toggle-user/<int:user_id>", methods=["POST"])
@login_required("Admin")
def toggle_user(user_id):
    db = get_db()
    user = db.execute(
        "SELECT id, role, active FROM users WHERE id=?",
        (user_id,)
    ).fetchone()

    if not user:
        db.close()
        return "User not found", 404

    if user["role"] == "Admin":
        db.close()
        return "Admin account cannot be changed here.", 403

    db.execute(
        "UPDATE users SET active=? WHERE id=?",
        (0 if user["active"] else 1, user_id)
    )
    db.commit()
    db.close()
    return redirect(url_for("admin"))



@app.route("/admin/delete-user/<int:user_id>", methods=["POST"])
@login_required("Admin")
def delete_user(user_id):
    db = get_db()
    user = db.execute(
        "SELECT id, role FROM users WHERE id=?",
        (user_id,)
    ).fetchone()

    if not user:
        db.close()
        return "User not found", 404

    if user["role"] == "Admin":
        db.close()
        return "Admin account cannot be deleted.", 403

    db.execute("DELETE FROM users WHERE id=?", (user_id,))
    db.commit()
    db.close()
    return redirect(url_for("admin"))


@app.route("/chat", methods=["POST"])
@login_required()
def chat():
    try:
        data_in = request.get_json(silent=True) or {}
        message = data_in.get("message", "").strip()

        if not message:
            return jsonify({"reply": "Gaaffii kee galchi."}), 400

        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            return jsonify({"reply": "Gemini API key hin argamne."}), 500

        role = session.get("role", "Student")

        instructions = {
            "Student": "Help students learn lessons, homework and prepare for exams.",
            "Teacher": "Help teachers prepare lessons, exams and analyze student results.",
            "Parent": "Help parents understand student progress and support learning.",
            "Admin": "Help school administrators with management, planning and reports."
        }

        instruction = instructions.get(
            role, instructions["Student"]
        )

        url = (
            "https://generativelanguage.googleapis.com/"
            "v1beta/models/gemini-3.5-flash-lite:generateContent"
        )

        data = {
            "system_instruction": {
                "parts": [{
                    "text": (
                        "You are LTA SMART AI of Lelisie's Talent Academy. "
                        + instruction +
                        " Support Afaan Oromoo, English and Amharic. "
                        "Reply in the language of the user's question."
                    )
                }]
            },
            "contents": [{
                "parts": [{"text": message}]
            }]
        }

        response = requests.post(
            url,
            params={"key": api_key},
            json=data,
            timeout=60
        )

        result = response.json()

        if response.status_code != 200:
            error = result.get("error", {}).get(
                "message", "Unknown error"
            )
            return jsonify({"reply": "Gemini API error: " + error}), 502

        answer = result["candidates"][0]["content"]["parts"][0]["text"]
        return jsonify({"reply": answer})

    except Exception as e:
        return jsonify({"reply": "Error: " + str(e)}), 500


@app.route("/health")
def health():
    return "LTA SMART AI is working"


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=False)
