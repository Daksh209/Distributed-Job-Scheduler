from __future__ import annotations

import os
import textwrap
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Distributed_Job_Scheduler_Final_Report.pdf"
REPO_URL = os.environ.get("GITHUB_REPO_URL", "https://github.com/Daksh209/Distributed-Job-Scheduler")

class PDF:
    def __init__(self) -> None:
        self.objects: list[bytes] = []
        self.pages: list[int] = []
        self.current: list[str] = []
        self.page_w = 612
        self.page_h = 792
        self.objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
        self.objects.append(b"")
        self.objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
        self.objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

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
        self.objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.page_w} {self.page_h}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_id} 0 R >>".encode("ascii")
        )
        self.objects.append(b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream")

    def text(self, x: int, y: int, text: str, size: int = 10, bold: bool = False, color=(23, 32, 51)) -> None:
        r, g, b = [value / 255 for value in color]
        font = "F2" if bold else "F1"
        self.current.append(f"{r:.3f} {g:.3f} {b:.3f} rg")
        self.current.append(f"BT /{font} {size} Tf {x} {y} Td ({escape_pdf_text(text)}) Tj ET")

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
        self.text(x + 10, y + h - 18, title, size=9, bold=True)
        if subtitle:
            self.paragraph(x + 10, y + h - 32, subtitle, width=max(20, int(w / 6)), size=7, leading=9)


def escape_pdf_text(text: str) -> str:
    return text.encode("latin-1", errors="replace").decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def main() -> None:
    pdf = PDF()
    cover(pdf)
    deliverables(pdf)
    architecture(pdf)
    database(pdf)
    backend_frontend(pdf)
    tests_and_tradeoffs(pdf)
    pdf.save(OUT)
    print(OUT)


def cover(pdf: PDF) -> None:
    pdf.new_page()
    pdf.rect(0, 0, 612, 792, fill=(248, 251, 255), stroke=(248, 251, 255))
    pdf.rect(42, 600, 528, 120, fill=(15, 23, 42), stroke=(15, 23, 42))
    pdf.text(66, 680, "Distributed Job Scheduler", size=28, bold=True, color=(255, 255, 255))
    pdf.text(66, 650, "Intern Assignment Report", size=15, color=(219, 231, 255))
    pdf.text(66, 624, "Reliable asynchronous jobs, queues, workers, retries, DLQ, metrics, and dashboard", size=9, color=(198, 210, 225))
    y = 552
    y = pdf.paragraph(
        54,
        y,
        "This PDF is prepared according to the assignment deliverables. It includes setup instructions, architecture diagram, ER diagram, API documentation, design decisions, and automated test summary. The complete runnable source code is provided through the GitHub repository link.",
        width=92,
        size=11,
        leading=16,
    )
    y -= 18
    pdf.text(54, y, "GitHub Repository URL", size=12, bold=True)
    y = pdf.paragraph(210, y, REPO_URL, width=58, size=11, leading=14)
    pdf.line(210, y + 10, 520, y + 10, color=(37, 99, 235), width=0.8)
    y -= 18
    pdf.text(54, y, "Local setup", size=12, bold=True)
    pdf.text(160, y, "pip install -r requirements.txt", size=10)
    y -= 16
    pdf.text(160, y, "python scheduler_app.py --db scheduler.db --port 8000", size=10)
    y -= 16
    pdf.text(160, y, "python -m scheduler.worker --db scheduler.db --concurrency 4", size=10)
    y -= 22
    pdf.text(54, y, "Docker", size=12, bold=True)
    pdf.text(160, y, "docker compose up --build", size=10)


def deliverables(pdf: PDF) -> None:
    pdf.new_page()
    y = pdf.heading("1. Assignment Deliverables Coverage", 740)
    rows = [
        ("Source code with setup instructions", "Provided through GitHub repository: https://github.com/Daksh209/Distributed-Job-Scheduler. Setup shown on cover and README."),
        ("Architecture diagram", "Included in Section 2 with API, database, dashboard, and worker tiers."),
        ("ER diagram", "Included in Section 3 with required entities and relationships."),
        ("API documentation", "Included in Section 4 with auth, project, queue, job, metrics, and retry endpoints."),
        ("Design decisions document", "Included in Section 5: SQLite tradeoff, atomic claims, retry strategy, dashboard polling, auth."),
        ("Automated tests", "Included in Section 5 and source appendix; tests cover auth, retries, DLQ, and concurrent workers."),
    ]
    y -= 8
    for title, body in rows:
        pdf.box(52, y - 35, 508, 42, title, body, fill=(248, 250, 252))
        y -= 54
    pdf.text(52, y - 10, "Evaluation focus addressed:", size=12, bold=True)
    y -= 34
    for item in [
        "System architecture: separated API, durable database state, and independent worker runtime.",
        "Database design: normalized schema, foreign keys, indexes, cascading behavior, and performance notes.",
        "Backend engineering: JWT auth, refresh tokens, validation, consistent error shape, pagination/filtering.",
        "Reliability and concurrency: BEGIN IMMEDIATE atomic claims, queue concurrency limits, retries, DLQ.",
        "Frontend and UX: responsive dashboard with queue health, jobs, logs, workers, cards, and charts.",
    ]:
        pdf.text(62, y, "- " + item, size=9)
        y -= 18


def architecture(pdf: PDF) -> None:
    pdf.new_page()
    y = pdf.heading("2. System Architecture Diagram", 740)
    pdf.paragraph(
        42,
        y,
        "The platform is split into an authenticated REST API, a relational SQLite state engine, and multiple worker processes. The dashboard consumes the same API as external clients.",
        width=95,
    )
    pdf.box(62, 570, 132, 58, "Web Dashboard", "Queue health, job explorer, workers, metrics", fill=(239, 246, 255))
    pdf.box(240, 570, 132, 58, "REST API", "Auth, projects, queues, jobs, metrics", fill=(236, 253, 245))
    pdf.box(418, 570, 132, 58, "SQLite DB", "Jobs, queues, users, executions, DLQ", fill=(255, 247, 237))
    pdf.line(194, 599, 240, 599, color=(37, 99, 235), width=1.5)
    pdf.line(372, 599, 418, 599, color=(37, 99, 235), width=1.5)
    pdf.box(142, 440, 132, 58, "Worker A", "Polls and atomically claims jobs", fill=(248, 250, 252))
    pdf.box(338, 440, 132, 58, "Worker B", "Executes concurrently with heartbeats", fill=(248, 250, 252))
    pdf.line(418, 570, 274, 498, color=(15, 23, 42))
    pdf.line(492, 570, 404, 498, color=(15, 23, 42))
    pdf.text(52, 370, "Job lifecycle", size=14, bold=True)
    states = [("Queued", 52), ("Scheduled", 142), ("Claimed", 252), ("Running", 362), ("Completed", 482)]
    for label, x in states:
        pdf.box(x, 310, 78, 40, label, fill=(239, 246, 255))
    for _, x in states[:-1]:
        pdf.line(x + 78, 330, x + 90, 330, color=(37, 99, 235), width=1.2)
    pdf.box(362, 235, 90, 40, "Retry", "fixed / linear / exp", fill=(255, 251, 235))
    pdf.box(472, 235, 78, 40, "DLQ", "permanent failures", fill=(254, 226, 226))
    pdf.line(400, 310, 407, 275, color=(183, 121, 31))
    pdf.line(452, 255, 472, 255, color=(194, 65, 58))


def database(pdf: PDF) -> None:
    pdf.new_page()
    y = pdf.heading("3. ER Diagram and Database Design", 740)
    boxes = [
        ("users", 50, 610), ("organizations", 205, 610), ("projects", 360, 610),
        ("queues", 205, 510), ("jobs", 360, 510), ("retry_policies", 50, 510),
        ("job_executions", 50, 400), ("job_logs", 205, 400), ("retry_history", 360, 400),
        ("workers", 50, 290), ("worker_heartbeats", 205, 290), ("dead_letter_queue", 360, 290),
        ("refresh_tokens", 50, 180), ("scheduled_jobs", 205, 180),
    ]
    for name, x, by in boxes:
        pdf.box(x, by, 125, 45, name, "PK UUID / indexed FKs", fill=(248, 250, 252))
    for x1, y1, x2, y2 in [
        (175, 632, 205, 632), (330, 632, 360, 632), (267, 610, 267, 555), (330, 532, 360, 532),
        (175, 532, 205, 532), (422, 510, 112, 445), (422, 510, 267, 445), (422, 510, 422, 445),
        (112, 335, 112, 400), (267, 335, 267, 290), (422, 510, 422, 335), (112, 610, 112, 225),
        (267, 510, 267, 225),
    ]:
        pdf.line(x1, y1, x2, y2, color=(100, 116, 139))
    y = 140
    pdf.paragraph(
        42,
        y,
        "Primary keys are text UUIDs. Foreign keys cascade along ownership paths from organizations to projects, queues, jobs, logs, executions, scheduled jobs, retry history, and DLQ records. Indexes support worker claim scans, status filters, batch lookup, worker health, logs, and execution history. SQLite WAL mode improves concurrent reads while workers write.",
        width=95,
        size=9,
        leading=13,
    )


def backend_frontend(pdf: PDF) -> None:
    pdf.new_page()
    y = pdf.heading("4. API Documentation and Dashboard", 740)
    endpoints = [
        ("POST", "/api/auth/register", "Register, hash password, issue JWT + refresh token"),
        ("POST", "/api/auth/login", "Login with specific account/password errors"),
        ("POST", "/api/auth/refresh", "Rotate refresh token and issue access token"),
        ("GET/POST", "/api/projects", "Project management"),
        ("GET/POST", "/api/projects/{id}/queues", "Queue config, priority, limits, stats"),
        ("PATCH", "/api/queues/{id}/pause|resume", "Pause and resume queue claiming"),
        ("POST", "/api/queues/{id}/jobs", "Immediate, delayed, scheduled, recurring jobs"),
        ("POST", "/api/queues/{id}/batch", "Batch enqueue"),
        ("GET", "/api/queues/{id}/jobs", "Pagination and filtering"),
        ("GET/POST", "/api/jobs/{id}", "Inspect job, logs, executions, retries, manual retry"),
        ("GET", "/api/projects/{id}/metrics", "Cards and charts for throughput, queue sizes, worker health"),
    ]
    for method, route, desc in endpoints:
        pdf.text(44, y, method, size=8, bold=True, color=(37, 99, 235))
        pdf.text(100, y, route, size=8, bold=True)
        pdf.paragraph(308, y, desc, width=42, size=8, leading=10)
        y -= 26
    y -= 8
    pdf.text(44, y, "Consistent error response", size=11, bold=True)
    y -= 18
    pdf.text(58, y, '{ "error": { "code": "...", "message": "...", "status": 400, "request_id": "..." } }', size=8)
    y -= 30
    pdf.paragraph(
        44,
        y,
        "The dashboard supports registration, login, logout, project creation, queue creation, queue pause/resume, job enqueueing, job inspection, worker monitoring, throughput charts, queue-depth charts, worker-health charts, job-status charts, and KPI cards.",
        width=94,
        size=9,
        leading=13,
    )


def tests_and_tradeoffs(pdf: PDF) -> None:
    pdf.new_page()
    y = pdf.heading("5. Design Decisions and Automated Tests", 740)
    decisions = [
        ("SQLite vs PostgreSQL", "SQLite keeps the assignment self-contained. The schema can move to PostgreSQL later using SELECT FOR UPDATE SKIP LOCKED."),
        ("Atomic claiming", "Workers use BEGIN IMMEDIATE and guarded status updates so simultaneous workers cannot claim the same job."),
        ("Retry strategy", "Fixed, linear, and exponential backoff are configurable through retry policies."),
        ("Authentication", "JWT access tokens are short-lived. Refresh tokens are stored as hashes and rotated on use. Passwords use bcrypt when installed with scrypt fallback."),
        ("Dashboard polling", "Five-second polling is simple, reliable, and sufficient for the assignment; WebSockets can be added later."),
    ]
    for title, body in decisions:
        pdf.text(54, y, title, size=11, bold=True)
        y = pdf.paragraph(190, y, body, width=62, size=9, leading=12) - 16
    y -= 8
    pdf.text(54, y, "Automated test coverage", size=12, bold=True)
    y -= 24
    for item in [
        "Password hashing, JWT access token validation, and refresh token rotation.",
        "Specific authentication errors for duplicate email and wrong password.",
        "Atomic claim behavior under queue concurrency limits.",
        "Simultaneous multi-worker claiming without duplicate job ownership.",
        "Retry history creation and dead letter queue routing.",
    ]:
        pdf.text(64, y, "- " + item, size=9)
        y -= 18
    y -= 10
    pdf.text(54, y, "Test command: python -m unittest discover -s tests", size=10, bold=True)


if __name__ == "__main__":
    main()
