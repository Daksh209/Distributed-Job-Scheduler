from __future__ import annotations

import os
import textwrap
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Project_Report_Distributed_Job_Scheduler.pdf"
REPO_URL = os.environ.get("GITHUB_REPO_URL", "https://github.com/YOUR_USERNAME/distributed-job-scheduler")


class PDF:
    def __init__(self) -> None:
        self.objects: list[bytes] = []
        self.pages: list[int] = []
        self.contents: list[int] = []
        self.current: list[str] = []
        self.page_w = 612
        self.page_h = 792
        self.objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
        self.objects.append(b"")
        self.objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
        self.objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
        self.font_regular = 3
        self.font_bold = 4

    def new_page(self) -> None:
        if self.current:
            self._finish_page()
        self.current = []

    def save(self, path: Path) -> None:
        if self.current:
            self._finish_page()
        kids = " ".join(f"{page_id} 0 R" for page_id in self.pages)
        self.objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(self.pages)} >>".encode("ascii")
        data = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for idx, obj in enumerate(self.objects, start=1):
            offsets.append(len(data))
            data.extend(f"{idx} 0 obj\n".encode("ascii"))
            data.extend(obj)
            data.extend(b"\nendobj\n")
        xref = len(data)
        data.extend(f"xref\n0 {len(self.objects) + 1}\n".encode("ascii"))
        data.extend(b"0000000000 65535 f \n")
        for offset in offsets[1:]:
            data.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
        data.extend(
            f"trailer\n<< /Size {len(self.objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
        )
        path.write_bytes(data)

    def _finish_page(self) -> None:
        stream = "\n".join(self.current).encode("latin-1", errors="replace")
        page_id = len(self.objects) + 1
        content_id = page_id + 1
        self.pages.append(page_id)
        self.contents.append(content_id)
        self.objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.page_w} {self.page_h}] "
            f"/Resources << /Font << /F1 {self.font_regular} 0 R /F2 {self.font_bold} 0 R >> >> "
            f"/Contents {content_id} 0 R >>".encode("ascii")
        )
        self.objects.append(b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream")

    def text(self, x: int, y: int, text: str, size: int = 10, bold: bool = False, color=(23, 32, 51)) -> None:
        r, g, b = [value / 255 for value in color]
        font = "F2" if bold else "F1"
        self.current.append(f"{r:.3f} {g:.3f} {b:.3f} rg")
        self.current.append(f"BT /{font} {size} Tf {x} {y} Td ({esc(text)}) Tj ET")

    def paragraph(self, x: int, y: int, text: str, width: int = 84, size: int = 10, leading: int = 14, bold=False) -> int:
        for line in textwrap.wrap(text, width=width):
            self.text(x, y, line, size=size, bold=bold)
            y -= leading
        return y

    def heading(self, text: str, y: int) -> int:
        self.text(42, y, text, size=18, bold=True, color=(15, 23, 42))
        self.line(42, y - 8, 570, y - 8, color=(37, 99, 235), width=1.2)
        return y - 28

    def rect(self, x: int, y: int, w: int, h: int, fill=(255, 255, 255), stroke=(220, 229, 239), width=1) -> None:
        fr, fg, fb = [value / 255 for value in fill]
        sr, sg, sb = [value / 255 for value in stroke]
        self.current.append(f"{fr:.3f} {fg:.3f} {fb:.3f} rg")
        self.current.append(f"{sr:.3f} {sg:.3f} {sb:.3f} RG")
        self.current.append(f"{width} w")
        self.current.append(f"{x} {y} {w} {h} re B")

    def line(self, x1: int, y1: int, x2: int, y2: int, color=(101, 116, 139), width=1) -> None:
        r, g, b = [value / 255 for value in color]
        self.current.append(f"{r:.3f} {g:.3f} {b:.3f} RG")
        self.current.append(f"{width} w")
        self.current.append(f"{x1} {y1} m {x2} {y2} l S")

    def box(self, x: int, y: int, w: int, h: int, title: str, subtitle: str = "", fill=(248, 250, 252)) -> None:
        self.rect(x, y, w, h, fill=fill)
        self.text(x + 10, y + h - 20, title, size=10, bold=True)
        if subtitle:
            self.paragraph(x + 10, y + h - 36, subtitle, width=max(20, int(w / 6)), size=8, leading=10)


def esc(text: str) -> str:
    return text.encode("latin-1", errors="replace").decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def cover(pdf: PDF) -> None:
    pdf.new_page()
    pdf.rect(0, 0, 612, 792, fill=(248, 251, 255), stroke=(248, 251, 255))
    pdf.rect(42, 610, 528, 110, fill=(15, 23, 42), stroke=(15, 23, 42))
    pdf.text(66, 678, "Distributed Job Scheduler", size=28, bold=True, color=(255, 255, 255))
    pdf.text(66, 650, "Engineering & Architecture Project Report", size=14, color=(219, 231, 255))
    pdf.text(66, 626, "Backend reliability, relational database design, workers, retries, DLQ, and dashboard metrics", size=9, color=(198, 210, 225))
    y = 560
    y = pdf.paragraph(
        54,
        y,
        "This report summarizes a production-inspired asynchronous job scheduling platform built with Python, SQLite, concurrent workers, JWT authentication, refresh tokens, retry policies, execution logs, dead letter queue handling, tests, Docker support, and a modern dashboard.",
        width=92,
        size=11,
        leading=16,
    )
    y -= 20
    pdf.text(54, y, "Repository Link", size=12, bold=True)
    pdf.text(170, y, REPO_URL, size=10, color=(37, 99, 235))
    y -= 24
    pdf.text(54, y, "Run Command", size=12, bold=True)
    pdf.text(170, y, "python scheduler_app.py --db scheduler.db --port 8000", size=10)
    y -= 18
    pdf.text(170, y, "python -m scheduler.worker --db scheduler.db --concurrency 4", size=10)
    y -= 36
    pdf.text(54, y, "Docker", size=12, bold=True)
    pdf.text(170, y, "docker compose up --build", size=10)


def architecture(pdf: PDF) -> None:
    pdf.new_page()
    y = pdf.heading("1. System Architecture", 740)
    pdf.paragraph(42, y, "The scheduler separates user-facing APIs, durable relational state, and independent worker processes. Workers coordinate through atomic database transactions so multiple worker instances can safely poll the same queues.", width=95)
    pdf.box(62, 550, 150, 62, "Dashboard", "Static HTML/CSS/JS management UI", fill=(239, 246, 255))
    pdf.box(232, 550, 150, 62, "REST API", "Auth, projects, queues, jobs, metrics", fill=(236, 253, 245))
    pdf.box(402, 550, 150, 62, "SQLite DB", "Normalized schema, WAL, indexes", fill=(255, 247, 237))
    pdf.line(212, 581, 232, 581, color=(37, 99, 235), width=1.5)
    pdf.line(382, 581, 402, 581, color=(37, 99, 235), width=1.5)
    pdf.box(132, 430, 150, 62, "Worker A", "Poll, claim, execute, heartbeat", fill=(248, 250, 252))
    pdf.box(332, 430, 150, 62, "Worker B", "Concurrent execution loop", fill=(248, 250, 252))
    pdf.line(402, 550, 282, 492, color=(15, 23, 42))
    pdf.line(482, 550, 432, 492, color=(15, 23, 42))
    y = 360
    for item in [
        "Client creates immediate, delayed, scheduled, recurring, or batch jobs through authenticated REST APIs.",
        "Jobs are persisted in queued or scheduled state with retry policy and queue metadata.",
        "Workers use BEGIN IMMEDIATE transactions to atomically claim eligible jobs and respect queue concurrency limits.",
        "Failures produce retry history or dead letter queue entries after max attempts are exhausted.",
    ]:
        pdf.text(54, y, "- " + item, size=10)
        y -= 18


def lifecycle(pdf: PDF) -> None:
    pdf.new_page()
    y = pdf.heading("2. Job Lifecycle and Reliability", 740)
    states = [("Queued", 54), ("Scheduled", 154), ("Claimed", 264), ("Running", 374), ("Completed", 484)]
    for label, x in states:
        pdf.box(x, 600, 82, 42, label, fill=(239, 246, 255))
    for _, x in states[:-1]:
        pdf.line(x + 82, 621, x + 100, 621, color=(37, 99, 235), width=1.5)
    pdf.box(374, 510, 100, 42, "Retry", "fixed / linear / exp", fill=(255, 251, 235))
    pdf.box(494, 510, 80, 42, "DLQ", "permanent fail", fill=(254, 226, 226))
    pdf.line(415, 600, 424, 552, color=(183, 121, 31), width=1.2)
    pdf.line(474, 531, 494, 531, color=(194, 65, 58), width=1.2)
    y = 440
    pdf.paragraph(42, y, "Every execution attempt is stored separately from the job record. This keeps job state compact while preserving complete execution logs, retry history, worker assignment, timestamps, and duration metrics.", width=95)
    y = 350
    for title, body in [
        ("Atomic claim", "The worker transaction updates status only when the job is still queued or scheduled."),
        ("Queue limits", "Concurrency is enforced per queue before each claim is committed."),
        ("Graceful shutdown", "Workers stop claiming new work, drain running jobs, then mark themselves offline."),
        ("Observability", "Dashboard cards and charts expose completed jobs, running jobs, retries, DLQ count, queue length, worker health, and throughput."),
    ]:
        pdf.text(54, y, title, size=11, bold=True)
        pdf.paragraph(170, y, body, width=66, size=10)
        y -= 42


def erd(pdf: PDF) -> None:
    pdf.new_page()
    y = pdf.heading("3. Relational Database Design", 740)
    boxes = [
        ("users", 50, 610), ("organizations", 205, 610), ("projects", 360, 610),
        ("queues", 205, 510), ("jobs", 360, 510), ("retry_policies", 50, 510),
        ("job_executions", 50, 400), ("job_logs", 205, 400), ("retry_history", 360, 400),
        ("workers", 50, 290), ("worker_heartbeats", 205, 290), ("dead_letter_queue", 360, 290),
        ("refresh_tokens", 50, 180), ("scheduled_jobs", 205, 180),
    ]
    for name, x, yb in boxes:
        pdf.box(x, yb, 125, 45, name, "PK UUID / FK indexed", fill=(248, 250, 252))
    for x1, y1, x2, y2 in [
        (175, 632, 205, 632), (330, 632, 360, 632), (267, 610, 267, 555), (330, 532, 360, 532),
        (175, 532, 205, 532), (422, 510, 112, 445), (422, 510, 267, 445), (422, 510, 422, 445),
        (112, 335, 112, 400), (267, 335, 267, 290), (422, 510, 422, 335), (112, 610, 112, 225),
        (267, 510, 267, 225),
    ]:
        pdf.line(x1, y1, x2, y2, color=(100, 116, 139))
    pdf.paragraph(42, 125, "The schema is normalized around users, organizations, projects, queues, jobs, executions, retry history, logs, workers, heartbeats, scheduled jobs, refresh tokens, and dead letter queue entries. Foreign keys cascade along ownership boundaries, and indexes support claim scans, status filtering, worker health, and job detail lookups.", width=95)


def api_and_tests(pdf: PDF) -> None:
    pdf.new_page()
    y = pdf.heading("4. API Surface and Dashboard", 740)
    rows = [
        ("POST", "/api/auth/register", "Create user, bcrypt/scrypt password hash, issue JWT + refresh token"),
        ("POST", "/api/auth/login", "Authenticate and issue token pair"),
        ("POST", "/api/auth/refresh", "Rotate refresh token and issue new access token"),
        ("POST", "/api/projects", "Create project under organization"),
        ("POST", "/api/projects/{id}/queues", "Create queue with priority, concurrency and retry policy"),
        ("POST", "/api/queues/{id}/jobs", "Enqueue immediate, delayed, scheduled, or recurring job"),
        ("POST", "/api/queues/{id}/batch", "Create batch jobs"),
        ("GET", "/api/projects/{id}/metrics", "Dashboard cards and chart data"),
        ("POST", "/api/jobs/{id}/retry", "Retry failed or dead job"),
    ]
    y = 690
    for method, route, desc in rows:
        pdf.text(44, y, method, size=9, bold=True, color=(37, 99, 235))
        pdf.text(92, y, route, size=9, bold=True)
        pdf.paragraph(270, y, desc, width=50, size=8, leading=10)
        y -= 30
    pdf.new_page()
    y = pdf.heading("5. Testing and Deployment", 740)
    for title, body in [
        ("Automated tests", "The unittest suite validates password hashing and token rotation, auth-specific errors, atomic queue claim behavior, simultaneous multi-worker claiming without duplicate jobs, retry history, and DLQ routing."),
        ("Docker", "Dockerfile and docker-compose.yml run the API/dashboard and a worker process with a shared SQLite volume."),
        ("Dashboard", "The UI includes login/register/logout, project creation, queue management, job explorer, execution detail inspection, KPI cards, and charts for throughput, queue depth, job status, and worker health."),
        ("Submission note", "The public GitHub repository should contain the complete runnable source code. This PDF is the architecture and engineering report for the evaluator."),
    ]:
        pdf.text(54, y, title, size=12, bold=True)
        y = pdf.paragraph(170, y, body, width=66, size=10, leading=14) - 18


def main() -> None:
    pdf = PDF()
    cover(pdf)
    architecture(pdf)
    lifecycle(pdf)
    erd(pdf)
    api_and_tests(pdf)
    pdf.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
