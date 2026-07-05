from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from .db import rows_to_dicts
from .retry import retry_delay_seconds


TERMINAL_STATUSES = {"completed", "dead"}


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None = None) -> str:
    return (dt or now()).replace(microsecond=0).isoformat()


def parse_time(value: str | None) -> datetime:
    if not value:
        return now()
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


def require_project_access(conn: sqlite3.Connection, user_id: str, project_id: str) -> None:
    row = conn.execute(
        """
        SELECT p.id
        FROM projects p
        JOIN organization_members m ON m.organization_id = p.organization_id
        WHERE p.id = ? AND m.user_id = ?
        """,
        (project_id, user_id),
    ).fetchone()
    if not row:
        raise PermissionError("Project not found or access denied.")


def require_queue_access(conn: sqlite3.Connection, user_id: str, queue_id: str) -> sqlite3.Row:
    row = conn.execute(
        """
        SELECT q.*
        FROM queues q
        JOIN projects p ON p.id = q.project_id
        JOIN organization_members m ON m.organization_id = p.organization_id
        WHERE q.id = ? AND m.user_id = ?
        """,
        (queue_id, user_id),
    ).fetchone()
    if not row:
        raise PermissionError("Queue not found or access denied.")
    return row


def create_organization(conn: sqlite3.Connection, user_id: str, name: str) -> dict:
    org_id = new_id()
    conn.execute("BEGIN")
    try:
        conn.execute(
            "INSERT INTO organizations(id, name, owner_user_id) VALUES (?, ?, ?)",
            (org_id, name, user_id),
        )
        conn.execute(
            "INSERT INTO organization_members(organization_id, user_id, role) VALUES (?, ?, 'owner')",
            (org_id, user_id),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"id": org_id, "name": name}


def create_project(conn: sqlite3.Connection, user_id: str, organization_id: str, name: str) -> dict:
    member = conn.execute(
        "SELECT 1 FROM organization_members WHERE organization_id = ? AND user_id = ?",
        (organization_id, user_id),
    ).fetchone()
    if not member:
        raise PermissionError("Organization not found or access denied.")
    project_id = new_id()
    conn.execute(
        "INSERT INTO projects(id, organization_id, name) VALUES (?, ?, ?)",
        (project_id, organization_id, name),
    )
    return {"id": project_id, "organization_id": organization_id, "name": name}


def create_queue(conn: sqlite3.Connection, user_id: str, project_id: str, data: dict) -> dict:
    require_project_access(conn, user_id, project_id)
    queue_id = new_id()
    conn.execute(
        """
        INSERT INTO queues(id, project_id, retry_policy_id, name, priority, concurrency_limit, paused)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            queue_id,
            project_id,
            data.get("retry_policy_id", "default"),
            data["name"],
            int(data.get("priority", 0)),
            int(data.get("concurrency_limit", 5)),
            int(bool(data.get("paused", False))),
        ),
    )
    return get_queue(conn, user_id, queue_id)


def get_queue(conn: sqlite3.Connection, user_id: str, queue_id: str) -> dict:
    row = require_queue_access(conn, user_id, queue_id)
    return dict(row)


def set_queue_paused(conn: sqlite3.Connection, user_id: str, queue_id: str, paused: bool) -> dict:
    require_queue_access(conn, user_id, queue_id)
    conn.execute("UPDATE queues SET paused = ? WHERE id = ?", (int(paused), queue_id))
    return get_queue(conn, user_id, queue_id)


def list_queues(conn: sqlite3.Connection, user_id: str, project_id: str) -> list[dict]:
    require_project_access(conn, user_id, project_id)
    return rows_to_dicts(
        conn.execute(
            """
            SELECT q.*,
                   SUM(CASE WHEN j.status IN ('queued', 'scheduled') THEN 1 ELSE 0 END) AS pending_jobs,
                   SUM(CASE WHEN j.status = 'running' THEN 1 ELSE 0 END) AS running_jobs,
                   SUM(CASE WHEN j.status = 'dead' THEN 1 ELSE 0 END) AS dead_jobs
            FROM queues q
            LEFT JOIN jobs j ON j.queue_id = q.id
            WHERE q.project_id = ?
            GROUP BY q.id
            ORDER BY q.priority DESC, q.created_at ASC
            """,
            (project_id,),
        ).fetchall()
    )


def create_retry_policy(conn: sqlite3.Connection, data: dict) -> dict:
    policy_id = data.get("id") or new_id()
    conn.execute(
        """
        INSERT INTO retry_policies(id, name, max_attempts, strategy, base_delay_seconds, max_delay_seconds)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            policy_id,
            data["name"],
            int(data.get("max_attempts", 3)),
            data.get("strategy", "exponential"),
            int(data.get("base_delay_seconds", 5)),
            int(data.get("max_delay_seconds", 300)),
        ),
    )
    return dict(conn.execute("SELECT * FROM retry_policies WHERE id = ?", (policy_id,)).fetchone())


def enqueue_job(conn: sqlite3.Connection, user_id: str, queue_id: str, data: dict) -> dict:
    queue = require_queue_access(conn, user_id, queue_id)
    policy = conn.execute("SELECT * FROM retry_policies WHERE id = ?", (queue["retry_policy_id"],)).fetchone()
    run_at = parse_time(data.get("run_at") or data.get("scheduled_at") or data.get("delay_until"))
    if "delay_seconds" in data:
        run_at = now() + timedelta(seconds=int(data["delay_seconds"]))
    status = "scheduled" if run_at > now() else "queued"
    job_id = new_id()
    conn.execute(
        """
        INSERT INTO jobs(
            id, queue_id, type, payload, status, priority, run_at, cron, batch_id,
            idempotency_key, max_attempts
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            job_id,
            queue_id,
            data["type"],
            json.dumps(data.get("payload", {}), separators=(",", ":")),
            status,
            int(data.get("priority", 0)),
            iso(run_at),
            data.get("cron"),
            data.get("batch_id"),
            data.get("idempotency_key"),
            int(data.get("max_attempts", policy["max_attempts"])),
        ),
    )
    if data.get("cron"):
        conn.execute(
            """
            INSERT INTO scheduled_jobs(id, queue_id, type, payload, cron, next_run_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (new_id(), queue_id, data["type"], json.dumps(data.get("payload", {})), data["cron"], iso(run_at)),
        )
    return get_job(conn, user_id, job_id)


def enqueue_batch(conn: sqlite3.Connection, user_id: str, queue_id: str, jobs: list[dict]) -> dict:
    batch_id = new_id()
    created = []
    conn.execute("BEGIN")
    try:
        for job in jobs:
            job["batch_id"] = batch_id
            created.append(enqueue_job(conn, user_id, queue_id, job))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"batch_id": batch_id, "jobs": created}


def materialize_due_recurring_jobs(conn: sqlite3.Connection) -> int:
    due = conn.execute(
        """
        SELECT *
        FROM scheduled_jobs
        WHERE enabled = 1 AND datetime(next_run_at) <= datetime('now')
        ORDER BY next_run_at ASC
        LIMIT 100
        """
    ).fetchall()
    count = 0
    conn.execute("BEGIN")
    try:
        for scheduled in due:
            conn.execute(
                """
                INSERT INTO jobs(id, queue_id, type, payload, status, priority, run_at, cron)
                VALUES (?, ?, ?, ?, 'queued', 0, datetime('now'), ?)
                """,
                (new_id(), scheduled["queue_id"], scheduled["type"], scheduled["payload"], scheduled["cron"]),
            )
            conn.execute(
                "UPDATE scheduled_jobs SET next_run_at = ? WHERE id = ?",
                (iso(next_cron_time(scheduled["cron"], now())), scheduled["id"]),
            )
            count += 1
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return count


def next_cron_time(expression: str, base: datetime) -> datetime:
    expression = expression.strip()
    if expression.startswith("@every "):
        value = expression.split(" ", 1)[1].strip()
        unit = value[-1]
        amount = int(value[:-1])
        seconds = amount * {"s": 1, "m": 60, "h": 3600}.get(unit, 60)
        return base + timedelta(seconds=seconds)
    fields = expression.split()
    if len(fields) == 5 and fields[0].startswith("*/"):
        minutes = int(fields[0][2:])
        return base + timedelta(minutes=minutes)
    return base + timedelta(minutes=1)


def get_job(conn: sqlite3.Connection, user_id: str, job_id: str) -> dict:
    row = conn.execute(
        """
        SELECT j.*
        FROM jobs j
        JOIN queues q ON q.id = j.queue_id
        JOIN projects p ON p.id = q.project_id
        JOIN organization_members m ON m.organization_id = p.organization_id
        WHERE j.id = ? AND m.user_id = ?
        """,
        (job_id, user_id),
    ).fetchone()
    if not row:
        raise PermissionError("Job not found or access denied.")
    return dict(row)


def list_jobs(conn: sqlite3.Connection, user_id: str, queue_id: str, filters: dict[str, Any]) -> dict:
    require_queue_access(conn, user_id, queue_id)
    limit = min(int(filters.get("limit", 50)), 200)
    offset = int(filters.get("offset", 0))
    params: list[Any] = [queue_id]
    where = ["queue_id = ?"]
    if filters.get("status"):
        where.append("status = ?")
        params.append(filters["status"])
    if filters.get("batch_id"):
        where.append("batch_id = ?")
        params.append(filters["batch_id"])
    sql_where = " AND ".join(where)
    total = conn.execute(f"SELECT COUNT(*) AS c FROM jobs WHERE {sql_where}", params).fetchone()["c"]
    rows = conn.execute(
        f"""
        SELECT * FROM jobs
        WHERE {sql_where}
        ORDER BY created_at DESC
        LIMIT ? OFFSET ?
        """,
        [*params, limit, offset],
    ).fetchall()
    return {"items": rows_to_dicts(rows), "total": total, "limit": limit, "offset": offset}


def retry_job(conn: sqlite3.Connection, user_id: str, job_id: str) -> dict:
    job = get_job(conn, user_id, job_id)
    if job["status"] not in {"failed", "dead"}:
        raise ValueError("Only failed or dead jobs can be manually retried.")
    conn.execute(
        """
        UPDATE jobs
        SET status = 'queued', attempts = 0, locked_by = NULL, locked_at = NULL,
            completed_at = NULL, updated_at = datetime('now')
        WHERE id = ?
        """,
        (job_id,),
    )
    conn.execute("DELETE FROM dead_letter_queue WHERE job_id = ?", (job_id,))
    return get_job(conn, user_id, job_id)


def claim_jobs(conn: sqlite3.Connection, worker_id: str, limit: int, queue_ids: list[str] | None = None) -> list[dict]:
    claimed: list[dict] = []
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            """
            INSERT OR IGNORE INTO workers(id, hostname, queues, status)
            VALUES (?, 'unknown', '[]', 'online')
            """,
            (worker_id,),
        )
        params: list[Any] = []
        queue_filter = ""
        if queue_ids:
            placeholders = ",".join("?" for _ in queue_ids)
            queue_filter = f"AND q.id IN ({placeholders})"
            params.extend(queue_ids)
        candidates = conn.execute(
            f"""
            SELECT j.id, q.concurrency_limit, q.id AS queue_id
            FROM jobs j
            JOIN queues q ON q.id = j.queue_id
            WHERE q.paused = 0
              AND j.status IN ('queued', 'scheduled')
              AND datetime(j.run_at) <= datetime('now')
              {queue_filter}
            ORDER BY q.priority DESC, j.priority DESC, j.created_at ASC
            LIMIT ?
            """,
            [*params, max(limit * 3, limit)],
        ).fetchall()
        for row in candidates:
            if len(claimed) >= limit:
                break
            running = conn.execute(
                """
                SELECT COUNT(*) AS c
                FROM jobs
                WHERE queue_id = ? AND status IN ('claimed', 'running')
                """,
                (row["queue_id"],),
            ).fetchone()["c"]
            if running >= row["concurrency_limit"]:
                continue
            updated = conn.execute(
                """
                UPDATE jobs
                SET status = 'claimed', locked_by = ?, locked_at = datetime('now'),
                    attempts = attempts + 1, updated_at = datetime('now')
                WHERE id = ? AND status IN ('queued', 'scheduled')
                """,
                (worker_id, row["id"]),
            ).rowcount
            if updated:
                job = dict(conn.execute("SELECT * FROM jobs WHERE id = ?", (row["id"],)).fetchone())
                execution_id = new_id()
                conn.execute(
                    """
                    INSERT INTO job_executions(id, job_id, worker_id, attempt, status)
                    VALUES (?, ?, ?, ?, 'claimed')
                    """,
                    (execution_id, job["id"], worker_id, job["attempts"]),
                )
                job["execution_id"] = execution_id
                claimed.append(job)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return claimed


def mark_running(conn: sqlite3.Connection, job_id: str, execution_id: str) -> None:
    conn.execute(
        "UPDATE jobs SET status = 'running', updated_at = datetime('now') WHERE id = ?",
        (job_id,),
    )
    conn.execute(
        "UPDATE job_executions SET status = 'running', started_at = datetime('now') WHERE id = ?",
        (execution_id,),
    )


def complete_job(conn: sqlite3.Connection, job_id: str, execution_id: str, logs: list[str]) -> None:
    conn.execute("BEGIN")
    try:
        conn.execute(
            """
            UPDATE jobs
            SET status = 'completed', completed_at = datetime('now'), updated_at = datetime('now')
            WHERE id = ?
            """,
            (job_id,),
        )
        conn.execute(
            """
            UPDATE job_executions
            SET status = 'completed', finished_at = datetime('now'),
                duration_ms = CAST((julianday('now') - julianday(started_at)) * 86400000 AS INTEGER)
            WHERE id = ?
            """,
            (execution_id,),
        )
        for message in logs:
            conn.execute(
                "INSERT INTO job_logs(id, job_id, execution_id, level, message) VALUES (?, ?, ?, 'info', ?)",
                (new_id(), job_id, execution_id, message),
            )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def fail_job(conn: sqlite3.Connection, job_id: str, execution_id: str, error: str) -> None:
    job = conn.execute(
        """
        SELECT j.*, rp.strategy, rp.base_delay_seconds, rp.max_delay_seconds
        FROM jobs j
        JOIN queues q ON q.id = j.queue_id
        JOIN retry_policies rp ON rp.id = q.retry_policy_id
        WHERE j.id = ?
        """,
        (job_id,),
    ).fetchone()
    if not job:
        return
    conn.execute("BEGIN")
    try:
        conn.execute(
            "UPDATE job_executions SET status = 'failed', finished_at = datetime('now'), error = ? WHERE id = ?",
            (error, execution_id),
        )
        conn.execute(
            "INSERT INTO job_logs(id, job_id, execution_id, level, message) VALUES (?, ?, ?, 'error', ?)",
            (new_id(), job_id, execution_id, error),
        )
        if job["attempts"] < job["max_attempts"]:
            delay = retry_delay_seconds(
                job["strategy"], job["base_delay_seconds"], job["max_delay_seconds"], job["attempts"]
            )
            scheduled_at = now() + timedelta(seconds=delay)
            conn.execute(
                """
                UPDATE jobs
                SET status = 'scheduled', run_at = ?, locked_by = NULL, locked_at = NULL,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (iso(scheduled_at), job_id),
            )
            conn.execute(
                """
                INSERT INTO retry_history(id, job_id, attempt, strategy, scheduled_at, error)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (new_id(), job_id, job["attempts"], job["strategy"], iso(scheduled_at), error),
            )
        else:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'dead', locked_by = NULL, locked_at = NULL, updated_at = datetime('now')
                WHERE id = ?
                """,
                (job_id,),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO dead_letter_queue(id, job_id, queue_id, reason)
                VALUES (?, ?, ?, ?)
                """,
                (new_id(), job_id, job["queue_id"], error),
            )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def heartbeat(conn: sqlite3.Connection, worker_id: str, hostname: str, queues: list[str], running_jobs: int) -> None:
    conn.execute(
        """
        INSERT INTO workers(id, hostname, queues, status, last_seen_at)
        VALUES (?, ?, ?, 'online', datetime('now'))
        ON CONFLICT(id) DO UPDATE SET
            hostname = excluded.hostname,
            queues = excluded.queues,
            status = 'online',
            last_seen_at = datetime('now')
        """,
        (worker_id, hostname, json.dumps(queues)),
    )
    conn.execute(
        "INSERT INTO worker_heartbeats(id, worker_id, running_jobs) VALUES (?, ?, ?)",
        (new_id(), worker_id, running_jobs),
    )


def set_worker_status(conn: sqlite3.Connection, worker_id: str, status: str) -> None:
    conn.execute(
        "UPDATE workers SET status = ?, last_seen_at = datetime('now') WHERE id = ?",
        (status, worker_id),
    )


def queue_metrics(conn: sqlite3.Connection, user_id: str, project_id: str) -> dict:
    require_project_access(conn, user_id, project_id)
    summary = conn.execute(
        """
        SELECT
            (SELECT COUNT(*)
             FROM jobs j JOIN queues q ON q.id = j.queue_id
             WHERE q.project_id = ? AND j.status = 'completed') AS completed_jobs,
            (SELECT COUNT(*)
             FROM jobs j JOIN queues q ON q.id = j.queue_id
             WHERE q.project_id = ? AND j.status IN ('claimed', 'running')) AS running_jobs,
            (SELECT COUNT(*)
             FROM jobs j JOIN queues q ON q.id = j.queue_id
             WHERE q.project_id = ? AND j.status = 'dead') AS dead_jobs,
            (SELECT COUNT(*)
             FROM jobs j JOIN queues q ON q.id = j.queue_id
             WHERE q.project_id = ? AND j.status IN ('queued', 'scheduled')) AS queue_length,
            (SELECT COUNT(*)
             FROM retry_history rh
             JOIN jobs j ON j.id = rh.job_id
             JOIN queues q ON q.id = j.queue_id
             WHERE q.project_id = ?) AS retries,
            (SELECT COALESCE(AVG(je.duration_ms), 0)
             FROM job_executions je
             JOIN jobs j ON j.id = je.job_id
             JOIN queues q ON q.id = j.queue_id
             WHERE q.project_id = ? AND je.status = 'completed') AS average_execution_ms
        """,
        (project_id, project_id, project_id, project_id, project_id, project_id),
    ).fetchone()
    worker_counts = conn.execute(
        """
        SELECT
            SUM(CASE WHEN status = 'online' AND datetime(last_seen_at) >= datetime('now', '-30 seconds') THEN 1 ELSE 0 END) AS healthy,
            SUM(CASE WHEN status != 'online' OR datetime(last_seen_at) < datetime('now', '-30 seconds') THEN 1 ELSE 0 END) AS unhealthy,
            COUNT(*) AS total
        FROM workers
        """
    ).fetchone()
    status_rows = conn.execute(
        """
        SELECT j.status, COUNT(*) AS count
        FROM jobs j
        JOIN queues q ON q.id = j.queue_id
        WHERE q.project_id = ?
        GROUP BY j.status
        """,
        (project_id,),
    ).fetchall()
    throughput = conn.execute(
        """
        SELECT q.name AS queue, COUNT(*) AS completed_last_hour
        FROM jobs j
        JOIN queues q ON q.id = j.queue_id
        WHERE q.project_id = ?
          AND j.status = 'completed'
          AND datetime(j.completed_at) >= datetime('now', '-1 hour')
        GROUP BY q.id
        """,
        (project_id,),
    ).fetchall()
    queue_depth = conn.execute(
        """
        SELECT q.name AS queue,
               SUM(CASE WHEN j.status IN ('queued', 'scheduled') THEN 1 ELSE 0 END) AS pending,
               SUM(CASE WHEN j.status IN ('claimed', 'running') THEN 1 ELSE 0 END) AS running
        FROM queues q
        LEFT JOIN jobs j ON j.queue_id = q.id
        WHERE q.project_id = ?
        GROUP BY q.id
        ORDER BY q.priority DESC, q.created_at ASC
        """,
        (project_id,),
    ).fetchall()
    workers = conn.execute("SELECT * FROM workers ORDER BY last_seen_at DESC").fetchall()
    average_ms = int(summary["average_execution_ms"] or 0) if summary else 0
    return {
        "summary": {
            "completed_jobs": int(summary["completed_jobs"] or 0),
            "running_jobs": int(summary["running_jobs"] or 0),
            "average_execution_ms": average_ms,
            "retries": int(summary["retries"] or 0),
            "dead_jobs": int(summary["dead_jobs"] or 0),
            "queue_length": int(summary["queue_length"] or 0),
            "worker_health": {
                "healthy": int(worker_counts["healthy"] or 0),
                "unhealthy": int(worker_counts["unhealthy"] or 0),
                "total": int(worker_counts["total"] or 0),
            },
        },
        "jobs_by_status": rows_to_dicts(status_rows),
        "throughput": rows_to_dicts(throughput),
        "queue_depth": rows_to_dicts(queue_depth),
        "workers": rows_to_dicts(workers),
    }
