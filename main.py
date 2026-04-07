import os
os.environ["TF_ENABLE_ONEDNN_OPTS"] = "0"

import math
import sqlite3

from flask import Flask, request, render_template, jsonify, session, redirect, url_for
from PIL import Image
import numpy as np
from werkzeug.security import generate_password_hash, check_password_hash


app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-secret-key-change-me")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, "skin_disease_model.h5")
_MODEL = None


#Defining the classes

class_names  =["Cellulitis", "Impetigo", "Athelete-Foot", "Nail-Fungus", "Ringworm","Cutaneous-larva-migrans","Chickenpox", "Shingles"]

def get_model():
    global _MODEL
    if _MODEL is None:
        import tensorflow as tf  # imported lazily to avoid import-time issues
        _MODEL = tf.keras.models.load_model(MODEL_PATH, compile=False)
    return _MODEL


#Preparing the image before feeding it to the model
def preprocess_image(img, target_size):
    # Ensure 3-channel RGB input as expected by the model
    img = img.convert("RGB")
    img = img.resize(target_size)
    img = np.asarray(img, dtype=np.float32)
    img = np.expand_dims(img, axis=0)
    img = img / 255.0
    return img


DB_PATH = os.path.join(BASE_DIR, "app.db")


def init_db():
    """Create SQLite tables if they don't exist yet."""
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys = ON;")

    # --- Lightweight migration for older DBs ---
    # Older versions of this project used: users(id, name NOT NULL, email, password, role).
    # New schema removes 'name' from users and stores it in public profile tables instead.
    # If an old users table exists, we migrate it in-place to the new schema.
    try:
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users';")
        has_users = cur.fetchone() is not None
        if has_users:
            cur.execute("PRAGMA table_info(users);")
            cols = [r[1] for r in cur.fetchall()]  # (cid, name, type, notnull, dflt, pk)
            if "name" in cols:
                # Migrate to v2 schema.
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS users__v2 (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        email TEXT NOT NULL UNIQUE,
                        password TEXT NOT NULL,
                        role TEXT NOT NULL CHECK(role IN ('doctor','user'))
                    );
                    """
                )
                # Copy data from old users into new users__v2
                cur.execute(
                    """
                    INSERT OR IGNORE INTO users__v2 (id, email, password, role)
                    SELECT id, email, password, role FROM users;
                    """
                )
                cur.execute("DROP TABLE users;")
                cur.execute("ALTER TABLE users__v2 RENAME TO users;")
                conn.commit()
    except Exception:
        # If migration fails for any reason, don't crash app startup.
        # The API will surface errors (and we can fix with a more specific migration if needed).
        conn.rollback()

    # Core auth table (keep minimal: no public profile fields here)
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('doctor','user'))
        );
        """
    )

    # Public profiles (visible to other users)
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS doctor_profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL UNIQUE,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            address TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS user_profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL UNIQUE,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            address TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        """
    )

    # Appointments / requests
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doctor_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            message TEXT,
            status TEXT NOT NULL CHECK(status IN ('Pending','Accepted','Rejected')) DEFAULT 'Pending',
            timestamp TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY(doctor_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        """
    )

    # Legacy table support (older version of this project)
    # If present, we simply leave it in place; the upgraded app uses *_profiles instead.
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS doctors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            address TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL
        );
        """
    )

    conn.commit()
    conn.close()


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def is_logged_in():
    return bool(session.get("user_id"))


def current_role():
    return session.get("role")


def _json_error(message, status=400, extra=None):
    payload = {"ok": False, "error": message}
    if extra:
        payload.update(extra)
    return jsonify(payload), status


def _validate_email(email):
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        return None
    return email


def _require_float(name, value, min_v=None, max_v=None):
    try:
        f = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"Invalid {name}.")
    if min_v is not None and f < min_v:
        raise ValueError(f"{name} must be >= {min_v}.")
    if max_v is not None and f > max_v:
        raise ValueError(f"{name} must be <= {max_v}.")
    return f


def haversine_distance_km(lat1, lon1, lat2, lon2):
    """
    Haversine distance formula.
    distance = 2 * R * asin( sqrt( ... ) )
    R = 6371 km
    """
    R = 6371.0

    lat1 = math.radians(lat1)
    lon1 = math.radians(lon1)
    lat2 = math.radians(lat2)
    lon2 = math.radians(lon2)

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = (math.sin(dlat / 2) ** 2) + (math.cos(lat1) * math.cos(lat2) * (math.sin(dlon / 2) ** 2))
    c = 2 * math.asin(math.sqrt(a))
    return R * c


init_db()


#Defining the routes
@app.route("/", methods =["GET", "POST"])
def predict():
    if request.method == "POST":
        file = request.files["file"]

        if file:
            image = Image.open(file.stream)
            image = preprocess_image(image, target_size=(150,150))
            prediction = get_model().predict(image)
            predicted_index = int(np.argmax(prediction))
            predicted_class = class_names[predicted_index]
            confidence = round(float(np.max(prediction)) * 100.0, 2)

            return render_template("index.html", prediction=predicted_class, confidence=confidence)
        
    return render_template("index.html", confidence=None)


@app.route("/auth", methods=["GET"])
def auth():
    # Backwards-compatible page (modal UI is on the homepage).
    # Keeping it avoids breaking old links/bookmarks.
    return redirect(url_for("predict"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("predict"))


@app.route("/api/session", methods=["GET"])
def api_session():
    if not is_logged_in():
        return jsonify({"ok": True, "logged_in": False})
    return jsonify(
        {
            "ok": True,
            "logged_in": True,
            "role": session.get("role"),
            "public_name": session.get("public_name"),
        }
    )


@app.route("/api/login", methods=["POST"])
def api_login():
    payload = request.get_json(silent=True) or {}
    email = _validate_email(payload.get("email"))
    password = payload.get("password") or ""
    if not email or not password:
        return _json_error("Email and password are required.", 400)

    conn = get_conn()
    user = conn.execute("SELECT id, email, password, role FROM users WHERE email = ?", (email,)).fetchone()
    conn.close()

    if not user or not check_password_hash(user["password"], password):
        return _json_error("Invalid email or password.", 401)

    # Fetch public name (if profile exists) to show in UI
    conn = get_conn()
    public_name = None
    if user["role"] == "doctor":
        row = conn.execute("SELECT name FROM doctor_profiles WHERE user_id = ?", (user["id"],)).fetchone()
        public_name = row["name"] if row else None
    else:
        row = conn.execute("SELECT name FROM user_profiles WHERE user_id = ?", (user["id"],)).fetchone()
        public_name = row["name"] if row else None
    conn.close()

    session.clear()
    session["user_id"] = user["id"]
    session["role"] = user["role"]
    session["public_name"] = public_name

    return jsonify({"ok": True, "role": user["role"], "needs_profile": public_name is None})


@app.route("/api/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"ok": True})


@app.route("/api/signup", methods=["POST"])
def api_signup():
    payload = request.get_json(silent=True) or {}
    role = (payload.get("role") or "").strip().lower()
    email = _validate_email(payload.get("email"))
    password = payload.get("password") or ""

    # Name is collected during signup UI but stored as public profile later (second popup).
    # We still validate it here so UX stays friendly.
    name = (payload.get("name") or "").strip()

    if role not in ("user", "doctor"):
        return _json_error("Role must be User or Doctor.", 400)
    if not name:
        return _json_error("Name is required.", 400)
    if not email:
        return _json_error("Valid email is required.", 400)
    if not password or len(password) < 4:
        return _json_error("Password must be at least 4 characters.", 400)

    hashed = generate_password_hash(password)
    try:
        conn = get_conn()
        conn.execute(
            "INSERT INTO users (email, password, role) VALUES (?, ?, ?)",
            (email, hashed, role),
        )
        conn.commit()
        user = conn.execute("SELECT id, role FROM users WHERE email = ?", (email,)).fetchone()
        conn.close()
    except sqlite3.IntegrityError:
        return _json_error("Email already exists. Please use a different email.", 409)
    except Exception:
        return _json_error("Signup failed. Please try again.", 500)

    session.clear()
    session["user_id"] = user["id"]
    session["role"] = user["role"]
    session["public_name"] = None

    # The second popup will submit the public profile.
    return jsonify({"ok": True, "role": role, "needs_profile": True})


@app.route("/api/public-profile", methods=["POST"])
def api_public_profile():
    if not is_logged_in():
        return _json_error("Please log in first.", 401)

    payload = request.get_json(silent=True) or {}
    role = current_role()

    name = (payload.get("name") or "").strip()
    phone = (payload.get("phone") or "").strip()
    address = (payload.get("address") or "").strip()

    if not name:
        return _json_error("Name is required.", 400)
    if not phone:
        return _json_error("Phone number is required.", 400)

    conn = get_conn()
    try:
        if role == "doctor":
            if not address:
                return _json_error("Clinic address is required for doctors.", 400)
            latitude = _require_float("Latitude", payload.get("latitude"), -90, 90)
            longitude = _require_float("Longitude", payload.get("longitude"), -180, 180)
            conn.execute(
                """
                INSERT INTO doctor_profiles (user_id, name, phone, address, latitude, longitude)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    name=excluded.name,
                    phone=excluded.phone,
                    address=excluded.address,
                    latitude=excluded.latitude,
                    longitude=excluded.longitude
                """,
                (session["user_id"], name, phone, address, latitude, longitude),
            )
        else:
            # address is optional for users
            conn.execute(
                """
                INSERT INTO user_profiles (user_id, name, phone, address)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    name=excluded.name,
                    phone=excluded.phone,
                    address=excluded.address
                """,
                (session["user_id"], name, phone, address or None),
            )

        conn.commit()
    finally:
        conn.close()

    session["public_name"] = name
    return jsonify({"ok": True})


@app.route("/get_doctors", methods=["POST"])
def get_doctors():
    payload = request.get_json(silent=True) or {}

    if session.get("role") != "user":
        return jsonify({"error": "Unauthorized: login as User to view doctors.", "doctors": []}), 401

    lat_raw = payload.get("latitude")
    lon_raw = payload.get("longitude")

    try:
        lat = float(lat_raw)
        lon = float(lon_raw)
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid latitude/longitude.", "doctors": []}), 400

    conn = get_conn()
    doctors_rows = conn.execute(
        """
        SELECT dp.user_id AS doctor_id, dp.name, dp.phone, dp.address, dp.latitude, dp.longitude
        FROM doctor_profiles dp
        """
    ).fetchall()
    conn.close()

    results = []
    for d in doctors_rows:
        doc_lat = float(d["latitude"])
        doc_lon = float(d["longitude"])
        distance_km = haversine_distance_km(lat, lon, doc_lat, doc_lon)
        if distance_km > 150:
            continue
        results.append(
            {
                "doctor_id": d["doctor_id"],
                "name": d["name"],
                "phone": d["phone"],
                "address": d["address"],
                "distance_km": round(distance_km, 2),
            }
        )

    results.sort(key=lambda x: x["distance_km"])
    return jsonify({"doctors": results[:10]})


@app.route("/request_appointment", methods=["POST"])
def request_appointment():
    if session.get("role") != "user":
        return _json_error("Unauthorized: only Users can request appointments.", 401)

    payload = request.get_json(silent=True) or {}
    doctor_id = payload.get("doctor_id")
    message = (payload.get("message") or "").strip()

    try:
        doctor_id_int = int(doctor_id)
    except (TypeError, ValueError):
        return _json_error("Invalid doctor_id.", 400)

    conn = get_conn()
    try:
        # Validate doctor exists + has public profile
        exists = conn.execute(
            "SELECT 1 FROM users WHERE id = ? AND role = 'doctor'",
            (doctor_id_int,),
        ).fetchone()
        if not exists:
            return _json_error("Doctor not found.", 404)

        conn.execute(
            """
            INSERT INTO appointments (doctor_id, user_id, message, status)
            VALUES (?, ?, ?, 'Pending')
            """,
            (doctor_id_int, session["user_id"], message or None),
        )
        conn.commit()
    finally:
        conn.close()

    return jsonify({"ok": True})


@app.route("/get_doctor_requests", methods=["GET"])
def get_doctor_requests():
    if session.get("role") != "doctor":
        return _json_error("Unauthorized: only Doctors can view requests.", 401)

    doctor_id = session["user_id"]
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT
                a.id,
                a.message,
                a.status,
                a.timestamp,
                up.name AS user_name,
                up.phone AS user_phone,
                up.address AS user_address
            FROM appointments a
            LEFT JOIN user_profiles up ON up.user_id = a.user_id
            WHERE a.doctor_id = ?
            ORDER BY a.id DESC
            """,
            (doctor_id,),
        ).fetchall()
    finally:
        conn.close()

    data = []
    for r in rows:
        data.append(
            {
                "id": r["id"],
                "message": r["message"] or "",
                "status": r["status"],
                "timestamp": r["timestamp"],
                "user_name": r["user_name"] or "Unknown",
                "user_phone": r["user_phone"] or "",
                "user_address": r["user_address"] or "",
            }
        )
    return jsonify({"ok": True, "requests": data})


@app.route("/update_appointment_status", methods=["POST"])
def update_appointment_status():
    if session.get("role") != "doctor":
        return _json_error("Unauthorized: only Doctors can update requests.", 401)

    payload = request.get_json(silent=True) or {}
    appointment_id = payload.get("appointment_id")
    status = (payload.get("status") or "").strip().title()
    if status not in ("Accepted", "Rejected"):
        return _json_error("Status must be Accepted or Rejected.", 400)

    try:
        appt_id_int = int(appointment_id)
    except (TypeError, ValueError):
        return _json_error("Invalid appointment_id.", 400)

    conn = get_conn()
    try:
        cur = conn.execute(
            """
            UPDATE appointments
            SET status = ?
            WHERE id = ? AND doctor_id = ?
            """,
            (status, appt_id_int, session["user_id"]),
        )
        conn.commit()
        if cur.rowcount == 0:
            return _json_error("Appointment not found.", 404)
    finally:
        conn.close()

    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(debug=True, use_reloader=False)