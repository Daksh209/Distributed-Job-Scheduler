# Architecture

```mermaid
flowchart LR
  Browser["Web Dashboard"] --> API["ThreadingHTTPServer REST API"]
  Client["API Clients"] --> API
  API --> DB[("SQLite relational database")]
  WorkerA["Worker process A"] --> DB
  WorkerB["Worker process B"] --> DB
  WorkerA --> Handlers["Job handlers"]
  WorkerB --> Handlers
```

## Components

- Dashboard: static HTML/CSS/JavaScript served by the API process.
- REST API: validates requests, authenticates bearer tokens, manages organizations, projects, queues, jobs, retry policies, and metrics.
- Database: normalized SQLite schema with foreign keys, WAL mode, and indexes for queue polling, status filtering, and operational dashboards.
- Workers: independent processes that poll eligible queues, atomically claim jobs, execute jobs concurrently, write heartbeats, and drain gracefully on shutdown.
- Job handlers: isolated execution functions for `echo`, `sum`, `sleep`, `flaky`, and `fail`.

## Lifecycle

```mermaid
stateDiagram-v2
  [*] --> queued
  [*] --> scheduled
  scheduled --> claimed: run_at due
  queued --> claimed: worker atomic claim
  claimed --> running
  running --> completed
  running --> scheduled: retry delay
  running --> dead: attempts exhausted
```

## Atomic Claiming

Workers use `BEGIN IMMEDIATE` before selecting candidates and updating job rows. The update includes a status predicate, so only one worker can transition a job from `queued` or `scheduled` to `claimed`. Queue concurrency is checked inside the same transaction before claiming each job.
