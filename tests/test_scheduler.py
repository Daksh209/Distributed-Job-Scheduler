from __future__ import annotations

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from http import HTTPStatus
from pathlib import Path

from scheduler import auth, service
from scheduler.api import ApiError, SchedulerHandler
from scheduler.db import connect, init_db


class SchedulerTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmp.name) / "test.db")
        init_db(self.db_path)
        self.conn = connect(self.db_path)
        self.user = auth.create_user(self.conn, "user@example.com", "secret123")
        self.org = service.create_organization(self.conn, self.user["id"], "Org")
        self.project = service.create_project(self.conn, self.user["id"], self.org["id"], "Project")
        self.queue = service.create_queue(
            self.conn,
            self.user["id"],
            self.project["id"],
            {"name": "default", "concurrency_limit": 1, "priority": 5},
        )

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def test_password_hash_and_token_flow(self) -> None:
        row = self.conn.execute("SELECT * FROM users WHERE id = ?", (self.user["id"],)).fetchone()
        self.assertTrue(auth.verify_password("secret123", row["password_hash"]))
        self.assertFalse(auth.verify_password("wrong", row["password_hash"]))
        tokens = auth.issue_token_pair(self.conn, self.user["id"])
        self.assertEqual(auth.user_from_token(self.conn, tokens["access_token"])["email"], "user@example.com")
        rotated = auth.refresh_access_token(self.conn, tokens["refresh_token"])
        self.assertIsNotNone(rotated)
        self.assertIsNone(auth.refresh_access_token(self.conn, tokens["refresh_token"]))

    def test_auth_errors_are_specific(self) -> None:
        handler = object.__new__(SchedulerHandler)
        with self.assertRaises(ApiError) as duplicate:
            handler._route(
                self.conn,
                "POST",
                "/api/auth/register",
                {},
                {"email": "user@example.com", "password": "secret123"},
            )
        self.assertEqual(duplicate.exception.status, HTTPStatus.CONFLICT)
        self.assertEqual(duplicate.exception.message, "Email already exists.")

        with self.assertRaises(ApiError) as wrong_password:
            handler._route(
                self.conn,
                "POST",
                "/api/auth/login",
                {},
                {"email": "user@example.com", "password": "wrong"},
            )
        self.assertEqual(wrong_password.exception.status, HTTPStatus.UNAUTHORIZED)
        self.assertEqual(wrong_password.exception.message, "Incorrect password.")

    def test_atomic_claim_respects_queue_concurrency(self) -> None:
        for value in range(3):
            service.enqueue_job(
                self.conn,
                self.user["id"],
                self.queue["id"],
                {"type": "echo", "payload": {"value": value}},
            )

        first = service.claim_jobs(self.conn, "worker-a", 3)
        second = service.claim_jobs(self.conn, "worker-b", 3)

        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 0)
        claimed = self.conn.execute("SELECT COUNT(*) AS c FROM jobs WHERE status = 'claimed'").fetchone()["c"]
        queued = self.conn.execute("SELECT COUNT(*) AS c FROM jobs WHERE status = 'queued'").fetchone()["c"]
        self.assertEqual(claimed, 1)
        self.assertEqual(queued, 2)

    def test_multiple_workers_claim_simultaneously_without_duplicates(self) -> None:
        queue = service.create_queue(
            self.conn,
            self.user["id"],
            self.project["id"],
            {"name": "parallel", "concurrency_limit": 20, "priority": 10},
        )
        for value in range(20):
            service.enqueue_job(
                self.conn,
                self.user["id"],
                queue["id"],
                {"type": "echo", "payload": {"value": value}},
            )

        def claim(worker_number: int) -> list[str]:
            conn = connect(self.db_path)
            try:
                jobs = service.claim_jobs(conn, f"worker-{worker_number}", 10, [queue["id"]])
                return [job["id"] for job in jobs]
            finally:
                conn.close()

        with ThreadPoolExecutor(max_workers=5) as executor:
            results = list(executor.map(claim, range(5)))

        claimed_ids = [job_id for group in results for job_id in group]
        self.assertEqual(len(claimed_ids), 20)
        self.assertEqual(len(set(claimed_ids)), 20)
        claimed_count = self.conn.execute(
            "SELECT COUNT(*) AS c FROM jobs WHERE queue_id = ? AND status = 'claimed'",
            (queue["id"],),
        ).fetchone()["c"]
        self.assertEqual(claimed_count, 20)

    def test_retry_history_then_dead_letter_queue(self) -> None:
        job = service.enqueue_job(
            self.conn,
            self.user["id"],
            self.queue["id"],
            {"type": "fail", "payload": {"message": "boom"}, "max_attempts": 2},
        )

        first = service.claim_jobs(self.conn, "worker-a", 1)[0]
        service.mark_running(self.conn, first["id"], first["execution_id"])
        service.fail_job(self.conn, first["id"], first["execution_id"], "boom")

        after_first = service.get_job(self.conn, self.user["id"], job["id"])
        self.assertEqual(after_first["status"], "scheduled")
        retries = self.conn.execute("SELECT COUNT(*) AS c FROM retry_history WHERE job_id = ?", (job["id"],)).fetchone()
        self.assertEqual(retries["c"], 1)

        self.conn.execute("UPDATE jobs SET run_at = datetime('now') WHERE id = ?", (job["id"],))
        second = service.claim_jobs(self.conn, "worker-b", 1)[0]
        service.mark_running(self.conn, second["id"], second["execution_id"])
        service.fail_job(self.conn, second["id"], second["execution_id"], "boom again")

        after_second = service.get_job(self.conn, self.user["id"], job["id"])
        self.assertEqual(after_second["status"], "dead")
        dlq = self.conn.execute("SELECT reason FROM dead_letter_queue WHERE job_id = ?", (job["id"],)).fetchone()
        self.assertEqual(dlq["reason"], "boom again")


if __name__ == "__main__":
    unittest.main()
