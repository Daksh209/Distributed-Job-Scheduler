# ER Diagram and Database Design

```mermaid
erDiagram
  users ||--o{ organizations : owns
  users ||--o{ organization_members : belongs
  users ||--o{ refresh_tokens : authenticates
  organizations ||--o{ organization_members : has
  organizations ||--o{ projects : contains
  projects ||--o{ queues : owns
  retry_policies ||--o{ queues : configures
  queues ||--o{ jobs : contains
  queues ||--o{ scheduled_jobs : schedules
  jobs ||--o{ job_executions : records
  jobs ||--o{ retry_history : retries
  jobs ||--o{ job_logs : logs
  jobs ||--o| dead_letter_queue : fails_to
  workers ||--o{ job_executions : runs
  workers ||--o{ worker_heartbeats : emits
```

## Keys and Constraints

- Every table uses a text UUID primary key except `schema_meta`.
- Foreign keys cascade from organizations to projects, queues, jobs, logs, executions, scheduled jobs, retry history, and DLQ records.
- Refresh tokens are stored as SHA-256 hashes and cascade when a user is deleted.
- `organization_members` has a composite primary key to avoid duplicate membership.
- Queue names are unique per project.
- Job idempotency keys are unique per queue, allowing safe client retries.
- Status fields are constrained with `CHECK` clauses to keep lifecycle states valid.

## Indexes

- `idx_jobs_claim(queue_id, status, run_at, priority)` supports worker polling.
- `idx_jobs_status(status, run_at)` supports dashboard filters and scheduled job scans.
- `idx_jobs_batch(batch_id)` supports batch inspection.
- `idx_exec_job(job_id, attempt)` and `idx_logs_job(job_id, created_at)` support job detail pages.
- `idx_workers_seen(status, last_seen_at)` supports worker health views.

## Normalization

Retry policy, queue configuration, execution attempts, retry events, logs, heartbeats, and DLQ records are separate tables. This avoids duplicating mutable configuration across jobs while preserving immutable execution history.

## Performance Notes

SQLite WAL mode allows concurrent readers while workers write. For a larger deployment, the same schema can move to PostgreSQL, replacing `BEGIN IMMEDIATE` with `SELECT ... FOR UPDATE SKIP LOCKED`.
