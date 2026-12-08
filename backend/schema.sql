-- Community Hall Management and Booking System: SQLite schema.
-- Safe to run repeatedly (everything is IF NOT EXISTS).

PRAGMA foreign_keys = ON;

-- Registered people. Passwords are never stored, only a salted PBKDF2 hash.
CREATE TABLE IF NOT EXISTS users (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  name          TEXT NOT NULL CHECK (length(name) BETWEEN 2 AND 80),
  email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
  phone         TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  password_salt TEXT NOT NULL,
  role          TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
  created_at    TEXT NOT NULL DEFAULT (datetime('now')),
  last_login_at TEXT
);

-- Login sessions. Only a hash of the session token is stored.
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

-- The halls that can be booked.
CREATE TABLE IF NOT EXISTS halls (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  name        TEXT NOT NULL UNIQUE,
  description TEXT NOT NULL DEFAULT '',
  capacity    INTEGER NOT NULL CHECK (capacity > 0),
  location    TEXT NOT NULL DEFAULT '',
  amenities   TEXT NOT NULL DEFAULT '',   -- comma separated
  is_active   INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

-- Booking requests. One row per request.
CREATE TABLE IF NOT EXISTS bookings (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id       INTEGER NOT NULL REFERENCES users(id),
  hall_id       INTEGER NOT NULL REFERENCES halls(id),
  event_date    TEXT NOT NULL CHECK (event_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
  event_type    TEXT NOT NULL,
  guests        INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 1000),
  contact_name  TEXT NOT NULL,
  contact_phone TEXT NOT NULL,
  contact_email TEXT NOT NULL DEFAULT '',
  message       TEXT NOT NULL DEFAULT '',
  status        TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'cancelled')),
  created_at    TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_bookings_hall_date ON bookings(hall_id, event_date);
CREATE INDEX IF NOT EXISTS idx_bookings_user ON bookings(user_id);

-- The database itself refuses to double-book: only one CONFIRMED booking per hall per day.
CREATE UNIQUE INDEX IF NOT EXISTS one_confirmed_per_hall_day
  ON bookings(hall_id, event_date) WHERE status = 'confirmed';

-- A person cannot have two open requests for the same hall and day.
CREATE UNIQUE INDEX IF NOT EXISTS one_pending_per_user_hall_day
  ON bookings(user_id, hall_id, event_date) WHERE status = 'pending';

-- History of every status change (who changed what, and when).
CREATE TABLE IF NOT EXISTS booking_status_log (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  booking_id INTEGER NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
  old_status TEXT,
  new_status TEXT NOT NULL,
  changed_by INTEGER REFERENCES users(id),
  changed_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_status_log_booking ON booking_status_log(booking_id);
