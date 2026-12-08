#!/usr/bin/env python3
"""Community Hall booking backend.

Serves the website and a small JSON API backed by a SQLite database.
Uses only the Python standard library (Python 3.9+), nothing to install.

    python3 backend/server.py                 # start the website + API
    python3 backend/server.py create-admin    # create (or promote) a manager account

Environment variables (all optional):
    HOST            interface to listen on        (default 127.0.0.1)
    PORT            port to listen on             (default 8000)
    HALL_DB         path of the SQLite file       (default backend/data/hall.db)
    COOKIE_SECURE   set to 1 when served over HTTPS
"""
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from http import cookies
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SITE_DIR = os.path.join(os.path.dirname(BASE_DIR), "community_hall_management_website")
SCHEMA_FILE = os.path.join(BASE_DIR, "schema.sql")
DB_PATH = os.environ.get("HALL_DB", os.path.join(BASE_DIR, "data", "hall.db"))

SESSION_DAYS = 7
PBKDF2_ROUNDS = 600_000
MAX_BODY = 20_000
EVENT_TYPES = {"Wedding", "Birthday party", "Meeting", "Family function", "Workshop", "Other"}
STATUSES = {"pending", "confirmed", "cancelled"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[0-9+() -]{7,20}$")
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")

SAMPLE_HALLS = [
    ("Community Grand Hall", "Spacious hall for weddings, receptions and large community gatherings.",
     300, "Main community area", "Stage,Air conditioning,Parking"),
    ("Harmony Function Hall", "A welcoming space for birthday parties, workshops and family functions.",
     150, "Community centre", "Stage,Seating,Parking"),
    ("Unity Meeting Space", "A comfortable option for meetings, classes and smaller celebrations.",
     60, "Local community block", "Seating,Projector,Wi-Fi"),
]


# ---------------------------------------------------------------- database
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)  # we manage transactions
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        with open(SCHEMA_FILE, encoding="utf-8") as f:
            conn.executescript(f.read())
        if conn.execute("SELECT COUNT(*) FROM halls").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO halls (name, description, capacity, location, amenities) VALUES (?,?,?,?,?)",
                SAMPLE_HALLS,
            )
    finally:
        conn.close()
    try:
        os.chmod(DB_PATH, 0o600)
    except OSError:
        pass


def now_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------- passwords
def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PBKDF2_ROUNDS)
    return digest.hex(), salt


def verify_password(password, stored_hash, salt):
    candidate, _ = hash_password(password, salt)
    return hmac.compare_digest(candidate, stored_hash)


_DUMMY_HASH, _DUMMY_SALT = hash_password("not-a-real-password")


def create_user(conn, name, email, phone, password, role="user"):
    pw_hash, salt = hash_password(password)
    cur = conn.execute(
        "INSERT INTO users (name, email, phone, password_hash, password_salt, role) VALUES (?,?,?,?,?,?)",
        (name, email, phone, pw_hash, salt, role),
    )
    return cur.lastrowid


# ---------------------------------------------------------------- login rate limit
_fail_lock = threading.Lock()
_failures = {}  # key -> [timestamps]
WINDOW = 15 * 60


def _recent(key):
    cutoff = time.time() - WINDOW
    stamps = [t for t in _failures.get(key, []) if t > cutoff]
    _failures[key] = stamps
    return stamps


def login_blocked(ip, email):
    with _fail_lock:
        return len(_recent(("ip", ip))) >= 20 or len(_recent(("acct", ip, email))) >= 5


def record_failure(ip, email):
    with _fail_lock:
        _recent(("ip", ip)).append(time.time())
        _recent(("acct", ip, email)).append(time.time())


def clear_failures(ip, email):
    with _fail_lock:
        _failures.pop(("acct", ip, email), None)


# ---------------------------------------------------------------- request handler
class ApiError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


def clean(value, field, min_len=0, max_len=200):
    if not isinstance(value, str):
        raise ApiError(400, f"{field} is required.")
    value = value.strip()
    if len(value) < min_len or len(value) > max_len:
        raise ApiError(400, f"{field} must be {min_len}-{max_len} characters." if min_len else
                       f"{field} must be at most {max_len} characters.")
    return value


def valid_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        raise ApiError(400, "Please choose a valid event date.")


def booking_json(row, admin=False):
    out = {
        "id": row["id"], "hall_id": row["hall_id"], "hall": row["hall_name"],
        "date": row["event_date"], "event": row["event_type"], "guests": row["guests"],
        "name": row["contact_name"], "phone": row["contact_phone"], "email": row["contact_email"],
        "message": row["message"], "status": row["status"], "created_at": row["created_at"],
    }
    if admin:
        out["account_email"] = row["account_email"]
    return out


BOOKING_SELECT = """SELECT b.*, h.name AS hall_name, u.email AS account_email
                    FROM bookings b JOIN halls h ON h.id = b.hall_id JOIN users u ON u.id = b.user_id"""


class Handler(SimpleHTTPRequestHandler):
    server_version = "HallServer"
    sys_version = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=SITE_DIR, **kwargs)

    # -- plumbing
    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        super().end_headers()

    def send_json(self, status, payload, extra_headers=None):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra_headers or []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            raise ApiError(415, "Content-Type must be application/json.")
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError(400, "Bad Content-Length.")
        if length > MAX_BODY:
            raise ApiError(413, "Request too large.")
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            raise ApiError(400, "Invalid JSON.")
        if not isinstance(data, dict):
            raise ApiError(400, "Invalid JSON.")
        return data

    def check_origin(self):
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):
            raise ApiError(403, "Cross-site request blocked.")

    def current_user(self, conn):
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        jar = cookies.SimpleCookie()
        try:
            jar.load(raw)
        except cookies.CookieError:
            return None
        morsel = jar.get("session")
        if not morsel:
            return None
        token_hash = hashlib.sha256(morsel.value.encode()).hexdigest()
        return conn.execute(
            """SELECT u.id, u.name, u.email, u.phone, u.role FROM sessions s
               JOIN users u ON u.id = s.user_id WHERE s.token_hash = ? AND s.expires_at > ?""",
            (token_hash, now_utc()),
        ).fetchone()

    def require_user(self, conn, admin=False):
        user = self.current_user(conn)
        if not user:
            raise ApiError(401, "Please log in first.")
        if admin and user["role"] != "admin":
            raise ApiError(403, "Manager access only.")
        return user

    def session_cookie(self, value, max_age):
        parts = [f"session={value}", "Path=/", "HttpOnly", "SameSite=Lax", f"Max-Age={max_age}"]
        if os.environ.get("COOKIE_SECURE") == "1" or self.headers.get("X-Forwarded-Proto") == "https":
            parts.append("Secure")
        return ("Set-Cookie", "; ".join(parts))

    # -- dispatch
    def dispatch(self, method):
        path = urlparse(self.path).path
        if not path.startswith("/api/"):
            if method == "GET":
                return super().do_GET()
            return self.send_json(405, {"error": "Method not allowed."})
        conn = connect()
        try:
            if method != "GET":
                self.check_origin()
            self.route(conn, method, path)
        except ApiError as e:
            self.send_json(e.status, {"error": e.message})
        except Exception:  # never leak internals to the browser
            self.log_error("unhandled error: %s", sys.exc_info()[1])
            self.send_json(500, {"error": "Something went wrong on the server."})
        finally:
            conn.close()

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_PATCH(self):
        self.dispatch("PATCH")

    def route(self, conn, method, path):
        query = parse_qs(urlparse(self.path).query)
        m = None
        if method == "GET" and path == "/api/me":
            user = self.current_user(conn)
            return self.send_json(200, {"user": dict(user) if user else None})
        if method == "GET" and path == "/api/halls":
            return self.halls(conn)
        if method == "GET" and path == "/api/availability":
            return self.availability(conn, query)
        if method == "POST" and path == "/api/register":
            return self.register(conn)
        if method == "POST" and path == "/api/login":
            return self.login(conn)
        if method == "POST" and path == "/api/logout":
            return self.logout(conn)
        if method == "POST" and path == "/api/bookings":
            return self.create_booking(conn)
        if method == "GET" and path == "/api/bookings/mine":
            return self.my_bookings(conn)
        m = re.fullmatch(r"/api/bookings/(\d+)/cancel", path)
        if method == "POST" and m:
            return self.cancel_booking(conn, int(m.group(1)))
        if method == "GET" and path == "/api/admin/bookings":
            return self.admin_bookings(conn)
        m = re.fullmatch(r"/api/admin/bookings/(\d+)", path)
        if method == "PATCH" and m:
            return self.admin_update(conn, int(m.group(1)))
        raise ApiError(404, "Not found.")

    # -- handlers
    def halls(self, conn):
        rows = conn.execute("SELECT * FROM halls WHERE is_active = 1 ORDER BY id").fetchall()
        self.send_json(200, {"halls": [
            {"id": r["id"], "name": r["name"], "description": r["description"], "capacity": r["capacity"],
             "location": r["location"], "amenities": [a for a in r["amenities"].split(",") if a]}
            for r in rows]})

    def availability(self, conn, query):
        try:
            hall_id = int(query.get("hall_id", [""])[0])
        except ValueError:
            raise ApiError(400, "hall_id is required.")
        month = query.get("month", [""])[0]
        if not MONTH_RE.match(month):
            raise ApiError(400, "month must look like 2026-12.")
        rows = conn.execute(
            """SELECT event_date, MAX(status = 'confirmed') AS confirmed FROM bookings
               WHERE hall_id = ? AND event_date LIKE ? AND status IN ('pending', 'confirmed')
               GROUP BY event_date""", (hall_id, month + "-%")).fetchall()
        self.send_json(200, {"dates": {r["event_date"]: "booked" if r["confirmed"] else "pending" for r in rows}})

    def register(self, conn):
        data = self.read_json()
        name = clean(data.get("name"), "Name", 2, 80)
        email = clean(data.get("email"), "Email", 3, 120).lower()
        phone = clean(data.get("phone"), "Phone", 7, 20)
        password = data.get("password")
        if not EMAIL_RE.match(email):
            raise ApiError(400, "Please enter a valid email address.")
        if not PHONE_RE.match(phone):
            raise ApiError(400, "Please enter a valid phone number.")
        if not isinstance(password, str) or not 8 <= len(password) <= 128:
            raise ApiError(400, "Password must be 8-128 characters.")
        try:
            user_id = create_user(conn, name, email, phone, password)
        except sqlite3.IntegrityError:
            raise ApiError(409, "An account with this email already exists.")
        self.start_session(conn, user_id, 201)

    def start_session(self, conn, user_id, status):
        token = secrets.token_urlsafe(32)
        expires = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now_utc(),))
        conn.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?,?,?)",
                     (hashlib.sha256(token.encode()).hexdigest(), user_id, expires))
        conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now_utc(), user_id))
        user = conn.execute("SELECT id, name, email, phone, role FROM users WHERE id = ?", (user_id,)).fetchone()
        self.send_json(status, {"user": dict(user)},
                       [self.session_cookie(token, SESSION_DAYS * 86400)])

    def login(self, conn):
        data = self.read_json()
        email = clean(data.get("email"), "Email", 1, 120).lower()
        password = data.get("password")
        if not isinstance(password, str) or len(password) > 128:
            raise ApiError(400, "Password is required.")
        ip = self.client_address[0]
        if login_blocked(ip, email):
            raise ApiError(429, "Too many failed attempts. Please wait 15 minutes and try again.")
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        ok = verify_password(password, row["password_hash"] if row else _DUMMY_HASH,
                             row["password_salt"] if row else _DUMMY_SALT)
        if not (row and ok):
            record_failure(ip, email)
            raise ApiError(401, "Incorrect email or password.")
        clear_failures(ip, email)
        self.start_session(conn, row["id"], 200)

    def logout(self, conn):
        raw = self.headers.get("Cookie") or ""
        jar = cookies.SimpleCookie()
        try:
            jar.load(raw)
        except cookies.CookieError:
            pass
        if "session" in jar:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?",
                         (hashlib.sha256(jar["session"].value.encode()).hexdigest(),))
        self.send_json(200, {"ok": True}, [self.session_cookie("", 0)])

    def create_booking(self, conn):
        user = self.require_user(conn)
        data = self.read_json()
        try:
            hall_id = int(data.get("hall_id"))
            guests = int(data.get("guests"))
        except (TypeError, ValueError):
            raise ApiError(400, "Please choose a hall and enter the number of guests.")
        event_date = clean(data.get("date"), "Event date", 10, 10)
        if valid_date(event_date) < date.today():
            raise ApiError(400, "The event date cannot be in the past.")
        event_type = clean(data.get("event"), "Event type", 1, 40)
        if event_type not in EVENT_TYPES:
            raise ApiError(400, "Please choose an event type.")
        name = clean(data.get("name"), "Name", 2, 80)
        phone = clean(data.get("phone"), "Phone", 7, 20)
        if not PHONE_RE.match(phone):
            raise ApiError(400, "Please enter a valid phone number.")
        email = (data.get("email") or "").strip() if isinstance(data.get("email") or "", str) else ""
        if email and not EMAIL_RE.match(email):
            raise ApiError(400, "Please enter a valid email address.")
        message = clean(data.get("message") or "", "Message", 0, 1000)
        hall = conn.execute("SELECT * FROM halls WHERE id = ? AND is_active = 1", (hall_id,)).fetchone()
        if not hall:
            raise ApiError(400, "That hall does not exist.")
        if not 1 <= guests <= hall["capacity"]:
            raise ApiError(400, f"{hall['name']} holds up to {hall['capacity']} guests.")
        try:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM bookings WHERE hall_id = ? AND event_date = ? AND status = 'confirmed'",
                            (hall_id, event_date)).fetchone():
                raise ApiError(409, "That date is already confirmed for another booking. Please choose another date.")
            try:
                cur = conn.execute(
                    """INSERT INTO bookings (user_id, hall_id, event_date, event_type, guests, contact_name,
                       contact_phone, contact_email, message) VALUES (?,?,?,?,?,?,?,?,?)""",
                    (user["id"], hall_id, event_date, event_type, guests, name, phone, email, message))
            except sqlite3.IntegrityError:
                raise ApiError(409, "You already have a pending request for this hall and date.")
            conn.execute("INSERT INTO booking_status_log (booking_id, old_status, new_status, changed_by) "
                         "VALUES (?, NULL, 'pending', ?)", (cur.lastrowid, user["id"]))
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        row = conn.execute(BOOKING_SELECT + " WHERE b.id = ?", (cur.lastrowid,)).fetchone()
        self.send_json(201, {"booking": booking_json(row)})

    def my_bookings(self, conn):
        user = self.require_user(conn)
        rows = conn.execute(BOOKING_SELECT + " WHERE b.user_id = ? ORDER BY b.id DESC", (user["id"],)).fetchall()
        self.send_json(200, {"bookings": [booking_json(r) for r in rows]})

    def change_status(self, conn, booking_id, new_status, actor, owner_only=False):
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
            if not row or (owner_only and row["user_id"] != actor["id"]):
                raise ApiError(404, "Booking not found.")
            if row["status"] != new_status:
                try:
                    conn.execute("UPDATE bookings SET status = ?, updated_at = ? WHERE id = ?",
                                 (new_status, now_utc(), booking_id))
                except sqlite3.IntegrityError:
                    raise ApiError(409, "Another booking is already confirmed for this hall and date.")
                conn.execute("INSERT INTO booking_status_log (booking_id, old_status, new_status, changed_by) "
                             "VALUES (?,?,?,?)", (booking_id, row["status"], new_status, actor["id"]))
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        return conn.execute(BOOKING_SELECT + " WHERE b.id = ?", (booking_id,)).fetchone()

    def cancel_booking(self, conn, booking_id):
        user = self.require_user(conn)
        self.read_json()
        row = self.change_status(conn, booking_id, "cancelled", user, owner_only=True)
        self.send_json(200, {"booking": booking_json(row)})

    def admin_bookings(self, conn):
        self.require_user(conn, admin=True)
        rows = conn.execute(BOOKING_SELECT + " ORDER BY b.id DESC").fetchall()
        self.send_json(200, {"bookings": [booking_json(r, admin=True) for r in rows]})

    def admin_update(self, conn, booking_id):
        admin = self.require_user(conn, admin=True)
        status = self.read_json().get("status")
        if status not in STATUSES:
            raise ApiError(400, "Status must be pending, confirmed or cancelled.")
        row = self.change_status(conn, booking_id, status, admin)
        self.send_json(200, {"booking": booking_json(row, admin=True)})


# ---------------------------------------------------------------- command line
def create_admin_cli():
    init_db()
    email = input("Manager email: ").strip().lower()
    if not EMAIL_RE.match(email):
        sys.exit("That does not look like an email address.")
    conn = connect()
    try:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            conn.execute("UPDATE users SET role = 'admin' WHERE id = ?", (existing["id"],))
            print(f"{email} already had an account and is now a manager.")
            return
        name = input("Full name: ").strip()
        phone = input("Phone number: ").strip()
        password = getpass.getpass("Password (8+ characters): ")
        if getpass.getpass("Repeat password: ") != password:
            sys.exit("Passwords did not match.")
        if len(name) < 2 or not PHONE_RE.match(phone) or not 8 <= len(password) <= 128:
            sys.exit("Please give a name, a valid phone number and a password of 8-128 characters.")
        create_user(conn, name, email, phone, password, role="admin")
        print(f"Manager account created for {email}.")
    finally:
        conn.close()


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "create-admin":
        return create_admin_cli()
    init_db()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Community Hall site running at http://{host}:{port}  (database: {DB_PATH})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
