# Distributed Job Scheduler

A production-inspired distributed job scheduling platform built with Python and SQLite. It includes JWT authentication with refresh tokens, bcrypt password hashing, organizations, projects, configurable queues, immediate/delayed/recurring/batch jobs, concurrent workers, atomic claims, heartbeats, retries, dead letter queue entries, execution logs, metrics, documentation, tests, and a responsive dashboard.

## Quick Start

Requirements: Python 3.11+.

```bash
pip install -r requirements.txt
python scheduler_app.py --db scheduler.db --port 8000
```

In another terminal, start a worker:

```bash
python -m scheduler.worker --db scheduler.db --concurrency 4
```

Open `http://127.0.0.1:8000`, register a user, click `Create demo project`, create or use the default queue, and enqueue jobs.

## Docker

Run the API/dashboard and worker together:

```bash
docker compose up --build
```

Then open `http://127.0.0.1:8000`.

For production-like use, set a strong `SCHEDULER_JWT_SECRET` in `docker-compose.yml` or your runtime environment.

## Job Types

- `echo`: returns the submitted payload.
- `sum`: sums `payload.values`.
- `sleep`: sleeps for `payload.seconds`, capped at 30 seconds.
- `flaky`: fails by `payload.fail_probability`.
- `fail`: always fails, useful for retry and DLQ testing.

## Example API Flow

```bash
curl -X POST http://127.0.0.1:8000/api/auth/register \
  -H "Content-Type: application/json" \
  -d "{\"email\":\"admin@example.com\",\"password\":\"password123\"}"
```

Use the returned `access_token` as `Authorization: Bearer <access_token>`. Use `refresh_token` with `/api/auth/refresh` when the access token expires.

## Tests

```bash
python -m unittest discover -s tests
```

## Deliverables

- Source code: `scheduler/`, `web/`, `scheduler_app.py`
- Setup instructions: this file
- Architecture diagram: `docs/architecture.md`
- ER diagram and schema notes: `docs/er_diagram.md`
- API documentation: `docs/api.md`
- Design decisions: `docs/design_decisions.md`
- Automated tests: `tests/`
