# Design Decisions

## Lightweight Stack

The project uses Python HTTP serving, threading, SQLite, and a small bcrypt dependency for production-style password hashing. This keeps setup simple while still demonstrating stronger authentication primitives. The trade-off is that validation and routing are hand-written instead of using a framework such as FastAPI.

## Authentication

Access tokens are signed JWTs with short expiration. Refresh tokens are high-entropy random secrets, stored only as SHA-256 hashes in the database, and rotated on use. Passwords are hashed with bcrypt when installed, with a secure scrypt fallback for local environments.

## SQLite as the Relational Store

SQLite provides a real relational database with transactions, foreign keys, indexes, and WAL mode. It is suitable for a local assignment and demonstrates the schema and concurrency model clearly. In production, PostgreSQL would be preferred for horizontal scale and stronger lock primitives.

## Atomic Claim Strategy

Workers claim jobs in a `BEGIN IMMEDIATE` transaction, check queue concurrency, then update the job state with a guarded predicate. This prevents duplicate execution even when several worker processes poll the same queue.

## Retry and DLQ

Retry policy is stored per queue. Each failed attempt writes a `job_executions` row, a `job_logs` row, and either a `retry_history` row with the next schedule time or a `dead_letter_queue` row when attempts are exhausted.

## Idempotency

Jobs support an optional `idempotency_key` unique within a queue. Clients can safely retry enqueue requests with the same key and avoid duplicate work.

## Recurring Jobs

The assignment asks for cron support. To avoid external dependencies, this implementation supports common interval forms (`@every 60s`, `@every 5m`, and `*/5 * * * *`). A production version would use a full cron parser and timezone-aware calendar scheduling.

## Dashboard Updates

The dashboard uses polling every five seconds instead of WebSockets. It includes KPI cards and canvas charts for throughput, queue sizes, job status, and worker health. Polling is simpler and reliable for the assignment. WebSockets are listed as a bonus extension in the assignment and can be layered on later.

## API Error Shape

All API failures use a consistent JSON envelope with `code`, `message`, `status`, and `request_id`. This makes frontend handling predictable and gives operators a request identifier for logs.

## Graceful Shutdown

Workers stop accepting new jobs when shutdown is requested, wait for in-flight futures to complete, mark themselves `offline`, and leave all execution history in the database.
