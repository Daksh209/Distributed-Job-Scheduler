from __future__ import annotations

import json
import logging
import mimetypes
import sqlite3
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import auth, service
from .db import connect, init_db, rows_to_dicts


LOGGER = logging.getLogger("scheduler.api")


class ApiError(Exception):
    def __init__(self, status: int, message: str, code: str = "api_error"):
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code


class SchedulerHandler(BaseHTTPRequestHandler):
    db_path: str
    web_root: Path

    def log_message(self, fmt: str, *args) -> None:
        LOGGER.info("%s - %s", self.address_string(), fmt % args)

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def do_PATCH(self) -> None:
        self._handle("PATCH")

    def _handle(self, method: str) -> None:
        conn = connect(self.db_path)
        request_id = str(uuid.uuid4())
        try:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = {k: v[-1] for k, v in parse_qs(parsed.query).items()}
            if not path.startswith("/api"):
                self._serve_static(path)
                return
            body = self._read_json() if method in {"POST", "PATCH"} else {}
            result = self._route(conn, method, path, query, body)
            self._json(HTTPStatus.OK, result)
        except ApiError as exc:
            self._error(exc.status, exc.code, exc.message, request_id)
        except PermissionError as exc:
            self._error(HTTPStatus.FORBIDDEN, "forbidden", str(exc), request_id)
        except json.JSONDecodeError:
            self._error(HTTPStatus.BAD_REQUEST, "invalid_json", "Request body must be valid JSON.", request_id)
        except (ValueError, KeyError, sqlite3.IntegrityError) as exc:
            self._error(HTTPStatus.BAD_REQUEST, "bad_request", str(exc), request_id)
        except Exception as exc:
            LOGGER.exception("Unhandled API error")
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "internal_error", str(exc), request_id)
        finally:
            conn.close()

    def _route(self, conn, method: str, path: str, query: dict, body: dict) -> dict:
        if method == "POST" and path == "/api/auth/register":
            email = _required(body, "email")
            password = _required(body, "password")
            existing = conn.execute("SELECT 1 FROM users WHERE email = ?", (email.lower().strip(),)).fetchone()
            if existing:
                raise ApiError(HTTPStatus.CONFLICT, "Email already exists.", "email_already_exists")
            user = auth.create_user(conn, email, password)
            tokens = auth.issue_token_pair(conn, user["id"])
            return {"user": user, "token": tokens["access_token"], **tokens}

        if method == "POST" and path == "/api/auth/login":
            row = conn.execute("SELECT * FROM users WHERE email = ?", (_required(body, "email").lower(),)).fetchone()
            if not row:
                raise ApiError(HTTPStatus.UNAUTHORIZED, "Account not found.", "account_not_found")
            if not auth.verify_password(_required(body, "password"), row["password_hash"]):
                raise ApiError(HTTPStatus.UNAUTHORIZED, "Incorrect password.", "incorrect_password")
            tokens = auth.issue_token_pair(conn, row["id"])
            return {"user": {"id": row["id"], "email": row["email"]}, "token": tokens["access_token"], **tokens}

        if method == "POST" and path == "/api/auth/refresh":
            tokens = auth.refresh_access_token(conn, _required(body, "refresh_token"))
            if not tokens:
                raise ApiError(HTTPStatus.UNAUTHORIZED, "Invalid or expired refresh token.", "invalid_refresh_token")
            return {"token": tokens["access_token"], **tokens}

        if method == "POST" and path == "/api/auth/logout":
            auth.revoke_refresh_token(conn, _required(body, "refresh_token"))
            return {"ok": True}

        user = self._current_user(conn)

        if method == "GET" and path == "/api/me":
            return {"user": user}

        if method == "POST" and path == "/api/organizations":
            return {"organization": service.create_organization(conn, user["id"], _required(body, "name"))}

        if method == "GET" and path == "/api/organizations":
            rows = conn.execute(
                """
                SELECT o.*
                FROM organizations o
                JOIN organization_members m ON m.organization_id = o.id
                WHERE m.user_id = ?
                ORDER BY o.created_at DESC
                """,
                (user["id"],),
            ).fetchall()
            return {"items": rows_to_dicts(rows)}

        if method == "POST" and path == "/api/projects":
            return {
                "project": service.create_project(
                    conn, user["id"], _required(body, "organization_id"), _required(body, "name")
                )
            }

        if method == "GET" and path == "/api/projects":
            rows = conn.execute(
                """
                SELECT p.*
                FROM projects p
                JOIN organization_members m ON m.organization_id = p.organization_id
                WHERE m.user_id = ?
                ORDER BY p.created_at DESC
                """,
                (user["id"],),
            ).fetchall()
            return {"items": rows_to_dicts(rows)}

        if method == "POST" and path == "/api/retry-policies":
            return {"retry_policy": service.create_retry_policy(conn, body)}

        if method == "GET" and path == "/api/retry-policies":
            return {"items": rows_to_dicts(conn.execute("SELECT * FROM retry_policies").fetchall())}

        parts = path.split("/")
        if len(parts) >= 5 and parts[1:4] == ["api", "projects", parts[3]]:
            project_id = parts[3]
            if method == "GET" and len(parts) == 5 and parts[4] == "queues":
                return {"items": service.list_queues(conn, user["id"], project_id)}
            if method == "POST" and len(parts) == 5 and parts[4] == "queues":
                return {"queue": service.create_queue(conn, user["id"], project_id, body)}
            if method == "GET" and len(parts) == 5 and parts[4] == "metrics":
                return service.queue_metrics(conn, user["id"], project_id)

        if len(parts) >= 4 and parts[1:3] == ["api", "queues"]:
            queue_id = parts[3]
            if method == "PATCH" and len(parts) == 5 and parts[4] == "pause":
                return {"queue": service.set_queue_paused(conn, user["id"], queue_id, True)}
            if method == "PATCH" and len(parts) == 5 and parts[4] == "resume":
                return {"queue": service.set_queue_paused(conn, user["id"], queue_id, False)}
            if method == "POST" and len(parts) == 5 and parts[4] == "jobs":
                return {"job": service.enqueue_job(conn, user["id"], queue_id, body)}
            if method == "POST" and len(parts) == 5 and parts[4] == "batch":
                return service.enqueue_batch(conn, user["id"], queue_id, body.get("jobs", []))
            if method == "GET" and len(parts) == 5 and parts[4] == "jobs":
                return service.list_jobs(conn, user["id"], queue_id, query)

        if len(parts) >= 4 and parts[1:3] == ["api", "jobs"]:
            job_id = parts[3]
            if method == "GET" and len(parts) == 4:
                job = service.get_job(conn, user["id"], job_id)
                logs = rows_to_dicts(conn.execute("SELECT * FROM job_logs WHERE job_id = ?", (job_id,)).fetchall())
                executions = rows_to_dicts(
                    conn.execute("SELECT * FROM job_executions WHERE job_id = ?", (job_id,)).fetchall()
                )
                retries = rows_to_dicts(conn.execute("SELECT * FROM retry_history WHERE job_id = ?", (job_id,)).fetchall())
                return {"job": job, "logs": logs, "executions": executions, "retries": retries}
            if method == "POST" and len(parts) == 5 and parts[4] == "retry":
                return {"job": service.retry_job(conn, user["id"], job_id)}

        raise ApiError(HTTPStatus.NOT_FOUND, "Route not found.", "route_not_found")

    def _current_user(self, conn) -> dict:
        header = self.headers.get("Authorization", "")
        token = header.removeprefix("Bearer ").strip() if header.startswith("Bearer ") else None
        user = auth.user_from_token(conn, token)
        if not user:
            raise ApiError(HTTPStatus.UNAUTHORIZED, "Missing or invalid bearer token.", "invalid_access_token")
        return user

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length == 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw)

    def _json(self, status: int, payload: dict) -> None:
        encoded = json.dumps(payload, indent=2, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(encoded)

    def _error(self, status: int, code: str, message: str, request_id: str) -> None:
        self._json(
            status,
            {
                "error": {
                    "code": code,
                    "message": message,
                    "status": int(status),
                    "request_id": request_id,
                }
            },
        )

    def _serve_static(self, path: str) -> None:
        target = self.web_root / ("index.html" if path == "/" else path.lstrip("/"))
        if not target.exists() or not target.is_file():
            target = self.web_root / "index.html"
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mimetypes.guess_type(target.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def _required(data: dict, key: str) -> str:
    value = data[key]
    if value in ("", None):
        raise ValueError(f"{key} is required.")
    return value


def run_server(db_path: str, host: str, port: int, web_root: str | Path) -> None:
    init_db(db_path)
    SchedulerHandler.db_path = db_path
    SchedulerHandler.web_root = Path(web_root)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    server = ThreadingHTTPServer((host, port), SchedulerHandler)
    LOGGER.info("Scheduler API listening on http://%s:%s", host, port)
    server.serve_forever()
