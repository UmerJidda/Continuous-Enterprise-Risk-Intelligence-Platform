# Phase 1A Setup Instructions

## Prerequisites

- Python 3.12+
- PostgreSQL 15+ (for production/integration work; unit tests use SQLite in-memory)

## Install

```bash
cd backend
pip install -e ".[dev]"
```

## Run unit tests (no database required)

```bash
pytest
```

## Run tests with coverage

```bash
pytest --cov=cerip --cov-report=term-missing
```

## Database setup (PostgreSQL)

```bash
# Set the connection string
export DATABASE_URL=postgresql+psycopg2://user:pass@localhost:5432/cerip

# Create the database (first time)
createdb cerip

# Run migrations
alembic upgrade head
```

## Create a new migration (after ORM model changes)

```bash
alembic revision --autogenerate -m "describe the change"
alembic upgrade head
```

## Environment variables

| Variable | Required | Description |
|----------|----------|-------------|
| `DATABASE_URL` | Yes (production) | PostgreSQL connection string |

## Package layout rationale

| Package | Responsibility |
|---------|---------------|
| `cerip.models` | Pydantic domain models and enums — no I/O, no DB imports |
| `cerip.persistence` | SQLAlchemy ORM models, session factory, repositories — all DB I/O |
| `cerip.validation` | Pure functions: identity generation, input sanitisation |
| `cerip.inventory` | Business logic service — orchestrates repositories, owns transactions |
| `cerip.api` | FastAPI routes (Phase 1B) — HTTP layer only |
| `cerip.discovery` | Discovery orchestration workers (Phase 2) |
