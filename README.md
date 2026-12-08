# Community Hall Management and Booking System

A website for browsing community halls, checking availability and requesting bookings, backed by a real database.

- **Customers** create an account, log in, request a booking and can cancel their own requests.
- **Managers** see every request and confirm or cancel it. A hall cannot be confirmed twice for the same day (the database itself enforces this).
- Everything is stored in a **SQLite database** (`backend/data/hall.db`): accounts, sessions, halls, bookings and a history of every status change.

## Run it (nothing to install, just Python 3.9+)

```bash
python3 backend/server.py
```

Open **http://localhost:8000**. The database file and the three sample halls are created automatically the first time.

Do not open `index.html` by double-clicking it. The page needs the server to load halls and save bookings.

### Create the manager account

```bash
python3 backend/server.py create-admin
```

It asks for an email, name, phone and password. Run it again with an existing customer's email to promote that account to manager.

## Project layout

| Path | What it is |
| --- | --- |
| `community_hall_management_website/` | The website: `index.html`, `style.css`, `script.js` |
| `backend/server.py` | The web server and JSON API |
| `backend/schema.sql` | The database tables |
| `backend/data/` | The live database (created at runtime, ignored by git) |

## Database tables

| Table | Holds |
| --- | --- |
| `users` | Name, email, phone, role (`user` / `admin`), salted password hash |
| `sessions` | Login sessions (only a hash of the token is stored) |
| `halls` | Name, description, capacity, location, amenities |
| `bookings` | Hall, date, event type, guests, contact details, status (`pending` / `confirmed` / `cancelled`) |
| `booking_status_log` | Who changed which booking to which status, and when |

## Security notes

- Passwords are hashed with PBKDF2-SHA256 (600,000 rounds, per-user salt); plain passwords are never stored or logged.
- Login sessions use an HttpOnly, SameSite cookie. After 5 failed logins for the same account from one address, further attempts are blocked for 15 minutes.
- All database access uses parameterised queries. Capacity, dates and double-booking are validated on the server, not just in the browser.
- Back up `backend/data/hall.db` regularly. It contains personal details, so keep it private.

## Putting it online

GitHub Pages only hosts static files, so it cannot run this server. Deploy on a host that can run Python (for example a small VPS, PythonAnywhere or Render). Serve it over HTTPS and set `COOKIE_SECURE=1`. Use `HOST=0.0.0.0` and `PORT` to choose the address, and `HALL_DB` to point the database at a persistent disk.

## Limits

No payments, email/SMS notifications or password reset yet. This is a college project; review security before using it with real customer data.
