from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable


SCHEMA_VERSION = 1


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=30, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_db(path: str | Path) -> None:
    conn = connect(path)
    try:
        for statement in _schema():
            conn.execute(statement)
        seed_default_retry_policy(conn)
    finally:
        conn.close()


def seed_default_retry_policy(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        INSERT OR IGNORE INTO retry_policies
            (id, name, max_attempts, strategy, base_delay_seconds, max_delay_seconds)
        VALUES
            ('default', 'Default exponential retry', 3, 'exponential', 5, 300)
        """
    )


def rows_to_dicts(rows: Iterable[sqlite3.Row]) -> list[dict]:
    return [dict(row) for row in rows]


def _schema() -> list[str]:
    return [
        """
        CREATE TABLE IF NOT EXISTS schema_meta (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """,
        f"INSERT OR IGNORE INTO schema_meta(version) VALUES ({SCHEMA_VERSION})",
        """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS refresh_tokens (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token_hash TEXT NOT NULL UNIQUE,
            expires_at TEXT NOT NULL,
            revoked_at TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS organizations (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            owner_user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS organization_members (
            organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL DEFAULT 'owner',
            PRIMARY KEY (organization_id, user_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (organization_id, name)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS retry_policies (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            max_attempts INTEGER NOT NULL CHECK (max_attempts >= 1),
            strategy TEXT NOT NULL CHECK (strategy IN ('fixed', 'linear', 'exponential')),
            base_delay_seconds INTEGER NOT NULL CHECK (base_delay_seconds >= 0),
            max_delay_seconds INTEGER NOT NULL CHECK (max_delay_seconds >= 0)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS queues (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            retry_policy_id TEXT NOT NULL REFERENCES retry_policies(id),
            name TEXT NOT NULL,
            priority INTEGER NOT NULL DEFAULT 0,
            concurrency_limit INTEGER NOT NULL DEFAULT 5 CHECK (concurrency_limit >= 1),
            paused INTEGER NOT NULL DEFAULT 0 CHECK (paused IN (0, 1)),
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (project_id, name)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY,
            queue_id TEXT NOT NULL REFERENCES queues(id) ON DELETE CASCADE,
            type TEXT NOT NULL,
            payload TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL CHECK (
                status IN ('queued', 'scheduled', 'claimed', 'running', 'completed', 'failed', 'dead')
            ),
            priority INTEGER NOT NULL DEFAULT 0,
            run_at TEXT NOT NULL DEFAULT (datetime('now')),
            cron TEXT,
            batch_id TEXT,
            idempotency_key TEXT,
            attempts INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 3,
            locked_by TEXT,
            locked_at TEXT,
            completed_at TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (queue_id, idempotency_key)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS scheduled_jobs (
            id TEXT PRIMARY KEY,
            queue_id TEXT NOT NULL REFERENCES queues(id) ON DELETE CASCADE,
            type TEXT NOT NULL,
            payload TEXT NOT NULL DEFAULT '{}',
            cron TEXT NOT NULL,
            next_run_at TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS job_executions (
            id TEXT PRIMARY KEY,
            job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
            worker_id TEXT REFERENCES workers(id) ON DELETE SET NULL,
            attempt INTEGER NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('claimed', 'running', 'completed', 'failed')),
            started_at TEXT,
            finished_at TEXT,
            duration_ms INTEGER,
            error TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS job_logs (
            id TEXT PRIMARY KEY,
            job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
            execution_id TEXT REFERENCES job_executions(id) ON DELETE CASCADE,
            level TEXT NOT NULL DEFAULT 'info',
            message TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS retry_history (
            id TEXT PRIMARY KEY,
            job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
            attempt INTEGER NOT NULL,
            strategy TEXT NOT NULL,
            scheduled_at TEXT NOT NULL,
            error TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS workers (
            id TEXT PRIMARY KEY,
            hostname TEXT NOT NULL,
            queues TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL CHECK (status IN ('starting', 'online', 'draining', 'offline')),
            started_at TEXT NOT NULL DEFAULT (datetime('now')),
            last_seen_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS worker_heartbeats (
            id TEXT PRIMARY KEY,
            worker_id TEXT NOT NULL REFERENCES workers(id) ON DELETE CASCADE,
            running_jobs INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS dead_letter_queue (
            id TEXT PRIMARY KEY,
            job_id TEXT NOT NULL UNIQUE REFERENCES jobs(id) ON DELETE CASCADE,
            queue_id TEXT NOT NULL REFERENCES queues(id) ON DELETE CASCADE,
            reason TEXT NOT NULL,
            failed_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_projects_org ON projects(organization_id)",
        "CREATE INDEX IF NOT EXISTS idx_queues_project ON queues(project_id)",
        "CREATE INDEX IF NOT EXISTS idx_jobs_claim ON jobs(queue_id, status, run_at, priority)",
        "CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, run_at)",
        "CREATE INDEX IF NOT EXISTS idx_jobs_batch ON jobs(batch_id)",
        "CREATE INDEX IF NOT EXISTS idx_exec_job ON job_executions(job_id, attempt)",
        "CREATE INDEX IF NOT EXISTS idx_logs_job ON job_logs(job_id, created_at)",
        "CREATE INDEX IF NOT EXISTS idx_workers_seen ON workers(status, last_seen_at)",
        "CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user ON refresh_tokens(user_id, expires_at)",
    ]
