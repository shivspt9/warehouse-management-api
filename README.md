# GridSync WMS — Backend API (`warehouse-management-api`)

Django REST Framework backend for the GridSync 5×5 Warehouse Management System.

## Live Deployment Links

- **Live Backend API (Vercel):** https://warehouse-management-api-lake.vercel.app
- **API Health Check:** https://warehouse-management-api-lake.vercel.app/api/health/
- **Live Frontend UI (Vercel):** https://warehouse-management-ui-gamma.vercel.app

## Requirements & Python Version

- **Python**: 3.12 (tested on Python 3.12.10)
- **Framework**: Django 5.2 + Django REST Framework 3.16
- **Authentication**: JWT (`djangorestframework-simplejwt` with refresh token rotation & blacklisting)
- **Database**: SQLite (local default) / PostgreSQL (production via `DATABASE_URL`)

## Setup & Installation

```bash
# 1. Create and activate virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment variables
cp .env.example .env
# Edit .env with SECRET_KEY and SEED_* credentials
```

## Environment Variables

| Variable | Description | Default / Example |
|---|---|---|
| `SECRET_KEY` | Django cryptographic secret key (required when `DEBUG=False`) | `replace-with-strong-key` |
| `DEBUG` | Enable debug mode (`True` for local dev, `False` for production) | `False` |
| `ALLOWED_HOSTS` | Comma-separated allowed hostnames | `localhost,127.0.0.1` |
| `DATABASE_URL` | PostgreSQL connection URL; omit for local SQLite | `postgresql://...` |
| `CORS_ALLOWED_ORIGINS` | Comma-separated frontend origins allowed by CORS | `http://localhost:5173` |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated trusted HTTPS/HTTP origins | `http://localhost:5173` |
| `JWT_ACCESS_TOKEN_MINUTES` | Access token lifetime in minutes | `30` |
| `JWT_REFRESH_TOKEN_DAYS` | Refresh token lifetime in days | `7` |
| `SEED_ADMIN_USERNAME` | Demo Admin username | `admin` |
| `SEED_ADMIN_EMAIL` | Demo Admin email | `admin@wms-demo.local` |
| `SEED_ADMIN_PASSWORD` | Demo Admin password (required for `seed_wms`) | — |
| `SEED_TECH_USERNAME` | Demo Technician username | `technician` |
| `SEED_TECH_EMAIL` | Demo Technician email | `tech@wms-demo.local` |
| `SEED_TECH_PASSWORD` | Demo Technician password (required for `seed_wms`) | — |
| `SEED_AUDITOR_USERNAME` | Demo Auditor username | `auditor` |
| `SEED_AUDITOR_EMAIL` | Demo Auditor email | `auditor@wms-demo.local` |
| `SEED_AUDITOR_PASSWORD` | Demo Auditor password (required for `seed_wms`) | — |

## Migrations & Seeding

```bash
python manage.py migrate
python manage.py seed_wms
```

`seed_wms` is idempotent and safe to run repeatedly:
- Creates the 5×5 warehouse grid (`A1` Transfer Point + 24 storage bays `A2`–`E5`)
- Creates/verifies `ADMIN`, `TECHNICIAN`, and `AUDITOR` users from `SEED_*` environment variables
- Seeds sample active pallets, historical transactions, 2 shuttles (`SH-01`, `SH-02`), and 7-day occupancy history

Pass `--reset-passwords` to update demo user passwords from environment variables.

## Running Locally

```bash
python manage.py runserver 127.0.0.1:8000
```

## API Endpoints

- `GET /api/health/` — Public health check + DB connectivity check
- `POST /api/auth/login/` — Issue JWT access & refresh tokens + user profile
- `POST /api/auth/refresh/` — Rotate refresh token & issue new access token
- `POST /api/auth/logout/` — Blacklist refresh token
- `GET /api/auth/me/` — Current authenticated user profile
- `GET / POST /api/users/` — List/search or create users (`ADMIN` only)
- `PATCH / DELETE /api/users/{id}/` — Update role/status or delete user (`ADMIN` only)
- `POST /api/users/{id}/reset-password/` — Reset user password (`ADMIN` only)
- `GET /api/locations/` — 5×5 grid state + live summary metrics
- `GET /api/locations/{code}/` — Single bay detail
- `POST /api/locations/{code}/unload/` — Unload pallet from bay (`ADMIN`, `TECHNICIAN`)
- `GET /api/pallets/` — List pallets (`?status=active|unloaded|all`)
- `POST /api/pallets/load/` — Load pallet into empty storage bay (`ADMIN`, `TECHNICIAN`)
- `GET /api/transactions/` — Audit log of load/unload operations
- `GET /api/dashboard/` — Live KPIs, recent activities, active pallet summary, 7-day trend
- `GET /api/dashboard/history/` — 7-day occupancy & free-capacity trend points
- `GET /api/shuttles/` — Shuttle status & battery telemetry (all roles)
- `PATCH /api/shuttles/{id}/` — Update shuttle telemetry (`ADMIN` only)

## Running Tests

```bash
python manage.py test -v 2
```

## Deploy to Render

Deploy this repository as a Render Blueprint:

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/shivspt9/warehouse-management-api)
