# EventSync - Live Workshop Check-In (Flask, SRS 03)

Real-time event registration + session check-in. Roles: **participant**, **volunteer checker**, **organizer**.

## Run in VS Code (Windows / Mac / Linux)
```bash
python -m venv venv
venv\Scripts\activate            # Windows   (Mac/Linux: source venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env           # Mac/Linux: cp .env.example .env   -> then set SECRET_KEY
python seed.py                   # creates DB + synthetic demo data
python run.py                    # open http://127.0.0.1:5000
```
Demo logins (password for all: `Passw0rd!`): `organizer1`, `volunteer1`, `volunteer2`, `participant01`..`participant10`.
Participants can also self-register at `/register`.

## Run tests
```bash
python -m pytest -q
```

## Two-browser demo (CP-4 / CP-5)
1. Browser A (normal window): login `volunteer1` -> **Check-in kiosk**. Browser B (incognito): login `volunteer2` -> **Dashboard** (live view). A third window: `participant01` -> register -> **Get new check-in code**.
2. In A, enter the code -> B updates within 3 s (see "last successful update" time). Repeat for 3 participants = 3 timestamped state changes (also in **Audit**, login `organizer1`).
3. Scan the same code again -> "Duplicate, not counted". Let a code expire (120 s) -> "expired". Stop the server -> B shows **DISCONNECTED - stale data**.
4. Concurrent proof: `pytest -k "two_kiosks or concurrent"`.
5. Hidden challenge (duplicate scan, code expired 20 s ago, other browser): check in, wait/expire, scan from the other kiosk -> idempotent success, count unchanged (`test_hidden_challenge_...`).

## Architecture
- Flask + Flask-SQLAlchemy (SQLite) + Flask-Login + Flask-WTF (CSRF). Live updates: **polling every 3 s** (`static/live.js`) - simple, works through proxies, no extra server. Page shows last update time and a stale warning on failure.
- Files: `app.py` routes/auth/errors, `services.py` business rules, `models.py` schema, `seed.py`, `schema.sql`, `templates/`, `static/`, `tests/`.

## Entities (ER)
User 1-N Registration N-1 EventSession N-1 Event; Registration 1-N ParticipantCode; Registration 1-0..1 Checkin; AuditEntry (actor -> User).

## Role-permission matrix
| Action | Participant | Volunteer | Organizer |
|---|---|---|---|
| Register for session / get own code | yes | no | no |
| Check-in kiosk + `/api/checkin` | no | yes | yes |
| Live attendance + `/api/summary` | no | yes | yes |
| Create event/session, revoke codes, audit | no | no | yes |

## Check-in rules (state transitions)
Order: unknown session -> invalid code -> wrong session -> **already checked in (idempotent OK)** -> revoked -> expired -> full -> accepted.
- No double counting: `UNIQUE(checkin.registration_id)`.
- No overbooking: atomic `UPDATE ... WHERE checked_in_count < capacity` + `CHECK(checked_in_count <= capacity)`; losing racer's transaction rolls back.
- New code revokes the previous one. Codes live `CODE_TTL_SECONDS` (default 120).

## Security / privacy
Server-side role checks (403 + audited), CSRF on every form and the JSON API, hashed passwords, input validation, secrets only in `.env` (not committed), safe error pages, only username stored (no Aadhaar/health/financial/address data), XSS-safe rendering.
Production notes: set `COOKIE_SECURE=1` on HTTPS, add login rate limiting, use PostgreSQL if scaling beyond one process.

## Acceptance criteria (define in your report)
1. 0 double-counted check-ins; attendance totals equal stored unique check-ins.
2. Two kiosks submitting the same check-in concurrently -> exactly one accepted.
3. Every accepted/rejected action appears in the audit log with actor, time, old/new state, result.

## Ethics / originality
This starter was generated with AI assistance - disclose it in your report, and make sure you can explain and modify every file in the viva.
