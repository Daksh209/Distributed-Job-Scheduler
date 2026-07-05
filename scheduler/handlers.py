from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass


@dataclass
class HandlerResult:
    output: dict
    logs: list[str]


def execute_job(job_type: str, payload_json: str) -> HandlerResult:
    payload = json.loads(payload_json or "{}")
    logs: list[str] = []

    if job_type == "echo":
        logs.append("Echo handler completed.")
        return HandlerResult({"echo": payload}, logs)

    if job_type == "sleep":
        seconds = min(float(payload.get("seconds", 1)), 30)
        logs.append(f"Sleeping for {seconds} seconds.")
        time.sleep(seconds)
        return HandlerResult({"slept": seconds}, logs)

    if job_type == "sum":
        values = payload.get("values", [])
        total = sum(float(value) for value in values)
        logs.append(f"Summed {len(values)} values.")
        return HandlerResult({"total": total}, logs)

    if job_type == "flaky":
        probability = float(payload.get("fail_probability", 0.5))
        if random.random() < probability:
            raise RuntimeError("Flaky handler failed by configured probability.")
        logs.append("Flaky handler succeeded.")
        return HandlerResult({"ok": True}, logs)

    if job_type == "fail":
        raise RuntimeError(payload.get("message", "Configured failure."))

    raise ValueError(f"Unknown job type: {job_type}")
