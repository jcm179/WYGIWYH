# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Project Is

WYGIWYH (What You Get Is What You Have) is an opinionated personal finance tracker. It supports multi-currency tracking, automated transaction rules, DCA investment tracking, net worth monitoring, and data import/export. It exposes a REST API for external integrations.

## Development Environment

The dev environment runs entirely via Docker Compose:

```bash
# Start all services (Django + Vite dev server + PostgreSQL)
docker compose -f docker-compose.dev.yml up -d

# Run Django management commands
docker compose -f docker-compose.dev.yml exec web python manage.py migrate
docker compose -f docker-compose.dev.yml exec web python manage.py createsuperuser

# View logs
docker compose -f docker-compose.dev.yml logs -f web
```

Copy `.env.example` to `.env` before starting. Key variables: `SECRET_KEY`, `SQL_*` credentials, `DEBUG=True`, `DJANGO_VITE_DEV_MODE=True`.

Dev services:
- Web app: `http://localhost:8000` (or `OUTBOUND_PORT`)
- Vite dev server: `http://localhost:5173` (hot reload for frontend)
- PostgreSQL: `localhost:5432`

## Running Tests

No test framework is currently configured in the project.

## Frontend Build

```bash
# Inside the frontend/ directory or via Docker
npm run dev     # Vite dev server (hot reload)
npm run build   # Production build → frontend/build/
```

Frontend source lives in [frontend/src/](frontend/src/). Vite bundles JS/CSS; output is served by WhiteNoise in production.

## Django Management Commands

```bash
python manage.py compilemessages   # Compile i18n translation files
python manage.py collectstatic     # Collect static files (production only)
python manage.py setup_users       # Initialize users (runs automatically on startup)
```

## Architecture

### Backend: Django Monolith with Feature Apps

All Django apps live in [app/apps/](app/apps/). Each subdirectory is a self-contained feature module:

| App | Role |
|-----|------|
| `transactions` | Core entity: income/expense records with splits and attachments |
| `accounts` | Financial accounts (bank, wallet, investment) |
| `currencies` | Currency definitions and exchange rates |
| `rules` | Pattern-matching engine for auto-modifying transactions |
| `dca` | Dollar-cost averaging / recurring investment tracking |
| `users` | Custom user model and profiles |
| `api` | DRF REST API (all apps expose endpoints here) |
| `import_app` / `export_app` | CSV/Excel import-export presets |
| `net_worth` | Asset/liability aggregation |
| `monthly_overview` / `yearly_overview` / `calendar_view` | Time-based aggregation views |
| `insights` | Financial analytics |
| `common` | Shared middleware, utilities, base models |

Django settings: [app/WYGIWYH/settings.py](app/WYGIWYH/settings.py)
URL root: [app/WYGIWYH/urls.py](app/WYGIWYH/urls.py)

### Frontend: HTMX + Alpine.js (no SPA framework)

Templates are server-rendered Django HTML. Dynamic behavior is added via:
- **HTMX** — async partial page updates (form submissions, live search, etc.)
- **Alpine.js** — lightweight client-side state
- **Hyperscript** — inline DOM scripting for simple interactions

Chart.js handles data visualizations. Bootstrap 5 + Tailwind CSS 4 + DaisyUI are used together for styling.

### Async Tasks: Procrastinate

Background jobs use [Procrastinate](https://procrastinate.readthedocs.io/) (PostgreSQL-backed async queue). Workers run via Supervisor alongside Gunicorn in both dev and production containers.

### REST API

Built with Django REST Framework + drf-spectacular (OpenAPI). API routes are under `/api/`. Swagger UI is available at `/api/docs/`.

### i18n

Translation files are in [app/locale/](app/locale/). After editing `.po` files, run `compilemessages`. Translations are managed via a Weblate integration (see `.github/workflows/translations.yml`).

## Production Deployment

```bash
docker compose -f docker-compose.prod.yml up -d
```

Uses a pre-built multi-arch image (`eitchtee/wygiwyh`). The production Dockerfile is a multi-stage build: Vite builds first, then Python. A single container runs Gunicorn + Procrastinate via Supervisor.

Key production env vars: `DEBUG=False`, `SECRET_KEY`, `HTTPS_ENABLED`, `URL`, `DJANGO_ALLOWED_HOSTS`, `TASK_WORKERS`.

OIDC authentication is supported via `django-allauth`; configure with `OIDC_*` environment variables.
