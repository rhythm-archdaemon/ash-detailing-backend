# Ash Detailing backend

Django + DRF API for the Ash Mobile Hand Carwash & Detailing booking site. It is headless: the
Next.js frontend talks to it over JSON. Staff manage everything through the staff API, with
Django admin as a fallback.

## Layout

```
apps/
  users/       Custom User (unique email) + shared API base classes (api.py)
  catalogue/   Services, vehicle types, add-ons, prices, discounts
                 pricing.py   the one place prices are worked out (quote)
                 services.py  catalogue save rules (save_service, set_discount)
  bookings/    Booking + BookedSlot
                 slots.py     slot vocabulary and rules (no DB)
                 services.py  availability, create/edit, confirm/reject/cancel
  staff/       Staff JSON API: login, bookings, dashboard numbers
config/        settings.py, settings_test.py, urls.py
test/          pytest suite
```

Rule of thumb: **business rules live in `services.py` / `pricing.py` / `slots.py`**. Views,
serializers, the admin and the seed command only translate to and from them.

## How bookings work

- A booking is `PENDING` until staff confirm it. Pending bookings hold nothing, so many people can
  request the same slot.
- Each day has a **morning** and **afternoon** slot. A one-slot service takes one; a full-day
  service takes both (its `slot` is always `FULL_DAY`).
- Confirming writes `BookedSlot` rows. A unique constraint on `(date, slot)` makes double-booking
  impossible, even under concurrent requests.
- Prices are **snapshotted** on the booking (`service_price`, `addons_price`, `discount_amount`,
  `total_price`), so later catalogue changes don't rewrite history. `total_price` is `null` for
  "price on request" services.
- Discounts: a percentage per service, per add-on, or for all services. The best one wins; they
  don't stack.

## Setup

```bash
uv sync                      # or: pip install -r <deps from pyproject.toml>
cp .env.example .env         # then edit SECRET_KEY, DATABASE_URL, ...
uv run python manage.py migrate
uv run python manage.py createsuperuser     # must have "staff status" to use the staff API
uv run python manage.py runserver
uv run python manage.py seed_bookings       # optional demo data (DEBUG only)
uv run pytest
```

### Resetting a database that has the old migrations

The migrations were regenerated (one `0001_initial` per app). A database created before that has
tables with a different shape, so reset it instead of migrating over it:

```bash
# Postgres: drop and recreate the schema
psql "$DATABASE_URL" -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
# SQLite: just delete db.sqlite3
uv run python manage.py migrate
```

## API

Docs while developing: `/api/schema/swagger-ui/` (set `ENABLE_API_DOCS=True` to expose elsewhere).

### Public (no login, rate limited)

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/api/catalogue/options/` | Active services, vehicle types, add-ons, final prices. `/api/booking/options/` is an alias. |
| GET | `/api/booking/availability/?month=YYYY-MM` | `{"taken": {"2026-12-05": ["MORNING"]}}`; free dates are omitted |
| GET | `/api/booking/availability/?date=YYYY-MM-DD` | `{"slots": {"MORNING": true, ...}, "full_day": true}` |
| POST | `/api/booking/` | Create a request. Send `slot` (`MORNING`/`AFTERNOON`) for one-slot services. Returns `reference`, `status`, `total_price`. Errors are keyed by field (`slot`, `date`, `vehicle_type`...). |

### Staff (session cookie + CSRF)

Auth flow for the frontend:

1. `GET /api/staff/auth/csrf/` returns `{"csrfToken": "..."}` (and sets the cookie).
2. Send that value as the `X-CSRFToken` header on every `POST`/`PUT`/`PATCH`, and use
   `credentials: "include"` on every request.
3. `POST /api/staff/auth/login/` with `{"username", "password"}`. Fetch a fresh CSRF token after
   login (Django rotates it).
4. `GET /api/staff/auth/me/`, `POST /api/staff/auth/logout/`.

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/api/staff/dashboard/?range=7\|30\|90` | Counts and requests-per-day chart data |
| GET | `/api/staff/bookings/` | Filters: `status`, `q`, `date_from`, `date_to`, `ordering` (`date`, `-date`, `created_at`, `-created_at`); paginated |
| POST | `/api/staff/bookings/` | Create (defaults to `CONFIRMED`; `status: "PENDING"` allowed). Optional `total_price` = agreed price |
| GET/PATCH/PUT | `/api/staff/bookings/{id}/` | Detail includes `slot_conflict` and `same_date`. Editing service, vehicle or add-ons re-prices |
| POST | `/api/staff/bookings/{id}/confirm\|reject\|cancel/` | `409` with `code` `slot_taken` or `wrong_status` |
| PATCH | `/api/staff/bookings/{id}/notes/` | `{"admin_notes": "..."}` |
| GET/POST/PATCH | `/api/catalogue/manage/services/`, `.../vehicle-types/`, `.../addons/` | No DELETE: retire with `{"is_active": false}` |
| POST/DELETE | `/api/catalogue/manage/services/{id}/image/` | Multipart `image`, max 5 MB |
| GET/PUT | `/api/catalogue/manage/discounts/all-services/` | `{"percent": 10, "is_active": true}`; `{"percent": null}` removes it |

Typical dashboard lists: pending = `/bookings/?status=PENDING&ordering=date`; upcoming =
`/bookings/?status=CONFIRMED&date_from=<today>&ordering=date`.

## Deployment notes

- `CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS` must list the frontend origin exactly.
- Frontend and API on **different sites** (e.g. `github.io` and `onrender.com`): set
  `CROSS_SITE_COOKIES=True`. Some browsers (Safari, Firefox strict mode) still block third-party
  cookies, so the reliable setup is one parent domain: `app.example.com` + `api.example.com`.
- Behind Render, set `NUM_PROXIES=1` so throttling sees real client IPs, and set `CACHE_URL` to a
  shared cache so limits hold across gunicorn workers.
- Uploaded images are written to `MEDIA_ROOT`, which is not served in production and is ephemeral
  on Render. Move to object storage (e.g. S3) before relying on service images.
- `MAILERS` is configured but nothing sends email yet.
