from __future__ import annotations

import argparse
import logging
import socket
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor

from .db import connect, init_db
from .handlers import execute_job
from . import service


LOGGER = logging.getLogger("scheduler.worker")


class Worker:
    def __init__(
        self,
        db_path: str,
        worker_id: str | None = None,
        queues: list[str] | None = None,
        concurrency: int = 4,
        poll_interval: float = 1.0,
    ):
        self.db_path = db_path
        self.worker_id = worker_id or f"worker-{uuid.uuid4()}"
        self.queues = queues or []
        self.concurrency = concurrency
        self.poll_interval = poll_interval
        self.stop_event = threading.Event()
        self.executor = ThreadPoolExecutor(max_workers=concurrency)
        self.futures: dict[Future, str] = {}

    def run(self) -> None:
        init_db(self.db_path)
        LOGGER.info("Worker %s starting with concurrency=%s", self.worker_id, self.concurrency)
        while not self.stop_event.is_set():
            self._reap_finished()
            running = len(self.futures)
            with connect(self.db_path) as conn:
                service.heartbeat(conn, self.worker_id, socket.gethostname(), self.queues, running)
                service.materialize_due_recurring_jobs(conn)
                capacity = max(0, self.concurrency - running)
                if capacity:
                    for job in service.claim_jobs(conn, self.worker_id, capacity, self.queues):
                        future = self.executor.submit(self._execute, job)
                        self.futures[future] = job["id"]
            time.sleep(self.poll_interval)
        self._drain()

    def shutdown(self) -> None:
        self.stop_event.set()

    def _execute(self, job: dict) -> None:
        with connect(self.db_path) as conn:
            service.mark_running(conn, job["id"], job["execution_id"])
        try:
            result = execute_job(job["type"], job["payload"])
            with connect(self.db_path) as conn:
                service.complete_job(conn, job["id"], job["execution_id"], result.logs)
            LOGGER.info("Completed job %s", job["id"])
        except Exception as exc:
            with connect(self.db_path) as conn:
                service.fail_job(conn, job["id"], job["execution_id"], str(exc))
            LOGGER.warning("Failed job %s: %s", job["id"], exc)

    def _reap_finished(self) -> None:
        for future in list(self.futures):
            if future.done():
                self.futures.pop(future)
                future.result()

    def _drain(self) -> None:
        with connect(self.db_path) as conn:
            service.set_worker_status(conn, self.worker_id, "draining")
        while self.futures:
            self._reap_finished()
            time.sleep(0.2)
        self.executor.shutdown(wait=True)
        with connect(self.db_path) as conn:
            service.set_worker_status(conn, self.worker_id, "offline")
        LOGGER.info("Worker %s stopped", self.worker_id)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a scheduler worker.")
    parser.add_argument("--db", default="scheduler.db")
    parser.add_argument("--worker-id")
    parser.add_argument("--queue", action="append", default=[])
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--poll-interval", type=float, default=1.0)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    worker = Worker(args.db, args.worker_id, args.queue, args.concurrency, args.poll_interval)
    try:
        worker.run()
    except KeyboardInterrupt:
        worker.shutdown()


if __name__ == "__main__":
    main()
