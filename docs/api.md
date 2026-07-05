# API Documentation

All endpoints return JSON. Authenticated endpoints require:

```text
Authorization: Bearer <token>
```

Error responses use a consistent envelope:

```json
{
  "error": {
    "code": "bad_request",
    "message": "name is required.",
    "status": 400,
    "request_id": "..."
  }
}
```

## Authentication

`POST /api/auth/register`

```json
{"email":"admin@example.com","password":"password123"}
```

`POST /api/auth/login`

```json
{"email":"admin@example.com","password":"password123"}
```

Response:

```json
{
  "user": {"id": "...", "email": "admin@example.com"},
  "access_token": "...",
  "refresh_token": "...",
  "token_type": "Bearer",
  "expires_in": 900
}
```

`POST /api/auth/refresh`

```json
{"refresh_token":"..."}
```

`POST /api/auth/logout`

```json
{"refresh_token":"..."}
```

## Organizations and Projects

- `GET /api/me`
- `POST /api/organizations` with `{"name":"Acme"}`
- `GET /api/organizations`
- `POST /api/projects` with `{"organization_id":"...","name":"Payments"}`
- `GET /api/projects`

## Retry Policies

- `GET /api/retry-policies`
- `POST /api/retry-policies`

```json
{
  "name": "Fast fixed retry",
  "max_attempts": 4,
  "strategy": "fixed",
  "base_delay_seconds": 10,
  "max_delay_seconds": 60
}
```

Strategies: `fixed`, `linear`, `exponential`.

## Queues

- `GET /api/projects/{project_id}/queues`
- `POST /api/projects/{project_id}/queues`
- `PATCH /api/queues/{queue_id}/pause`
- `PATCH /api/queues/{queue_id}/resume`

```json
{
  "name": "email",
  "priority": 10,
  "concurrency_limit": 5,
  "retry_policy_id": "default"
}
```

## Jobs

`POST /api/queues/{queue_id}/jobs`

Immediate:

```json
{"type":"echo","payload":{"message":"hello"}}
```

Delayed:

```json
{"type":"sleep","payload":{"seconds":5},"delay_seconds":30}
```

Scheduled:

```json
{"type":"echo","payload":{},"run_at":"2026-07-04T15:00:00+00:00"}
```

Recurring:

```json
{"type":"echo","payload":{},"cron":"@every 60s"}
```

Supported recurring syntax is intentionally small for this assignment: `@every Ns`, `@every Nm`, `@every Nh`, and minute expressions like `*/5 * * * *`.

Batch:

`POST /api/queues/{queue_id}/batch`

```json
{
  "jobs": [
    {"type":"echo","payload":{"n":1}},
    {"type":"sum","payload":{"values":[1,2,3]}}
  ]
}
```

Inspect:

- `GET /api/queues/{queue_id}/jobs?status=queued&limit=50&offset=0`
- `GET /api/jobs/{job_id}`
- `POST /api/jobs/{job_id}/retry`

## Metrics

`GET /api/projects/{project_id}/metrics`

Returns dashboard cards for completed jobs, running jobs, average execution time, retries, dead jobs, queue length, and worker health. It also returns chart data for throughput, queue sizes, job status, and worker health.
