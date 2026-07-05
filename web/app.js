let token = localStorage.getItem("scheduler_access_token") || localStorage.getItem("scheduler_token") || "";
let refreshToken = localStorage.getItem("scheduler_refresh_token") || "";
let currentProject = localStorage.getItem("scheduler_project") || "";
let activeView = "health";
let queues = [];

const $ = (id) => document.getElementById(id);

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.headers || {}),
    },
  });
  const data = await response.json();
  if (response.status === 401 && refreshToken && !options._retried) {
    const refreshed = await refreshAccessToken();
    if (refreshed) return api(path, { ...options, _retried: true });
  }
  if (!response.ok) throw new Error(errorMessage(data));
  return data;
}

function errorMessage(data) {
  if (data?.error?.message) return data.error.message;
  if (typeof data?.error === "string") return data.error;
  return "Request failed";
}

async function refreshAccessToken() {
  const response = await fetch("/api/auth/refresh", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshToken }),
  });
  if (!response.ok) return false;
  const data = await response.json();
  storeTokens(data);
  return true;
}

function storeTokens(data) {
  token = data.access_token || data.token;
  refreshToken = data.refresh_token || refreshToken;
  localStorage.setItem("scheduler_access_token", token);
  localStorage.setItem("scheduler_token", token);
  if (refreshToken) localStorage.setItem("scheduler_refresh_token", refreshToken);
  $("logout").hidden = false;
}

async function logout() {
  const tokenToRevoke = refreshToken;
  clearSession();
  resetDashboard();
  if (!tokenToRevoke) return;
  try {
    await fetch("/api/auth/logout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: tokenToRevoke }),
    });
  } catch {
    // Local logout should still succeed even if the revoke request cannot complete.
  }
}

function clearSession() {
  token = "";
  refreshToken = "";
  currentProject = "";
  queues = [];
  localStorage.removeItem("scheduler_access_token");
  localStorage.removeItem("scheduler_refresh_token");
  localStorage.removeItem("scheduler_token");
  localStorage.removeItem("scheduler_project");
  $("session").textContent = "Not signed in";
  $("project-select").innerHTML = "";
  $("job-queue").innerHTML = "";
  $("logout").hidden = true;
}

function resetDashboard() {
  $("summary-cards").innerHTML = "";
  $("queue-list").innerHTML = "";
  $("job-list").innerHTML = "";
  $("worker-list").innerHTML = "";
  $("throughput").innerHTML = "";
  $("job-detail").textContent = "Select a job to inspect its executions, logs, and retry history.";
  ["throughput-chart", "status-chart", "queue-depth-chart", "worker-status-chart"].forEach((id) => clearChart($(id)));
}

function bind() {
  $("register").onclick = () => authenticate("/api/auth/register");
  $("login").onclick = () => authenticate("/api/auth/login");
  $("logout").onclick = logout;
  $("bootstrap").onclick = bootstrapDemo;
  $("refresh").onclick = refresh;
  $("project-select").onchange = (event) => {
    currentProject = event.target.value;
    localStorage.setItem("scheduler_project", currentProject);
    refresh();
  };
  $("queue-form").onsubmit = createQueue;
  $("job-form").onsubmit = enqueueJob;
  $("job-filter").onchange = renderJobs;
  document.querySelectorAll("nav button").forEach((button) => {
    button.onclick = () => switchView(button.dataset.view);
  });
}

async function authenticate(path) {
  setAuthMessage("");
  try {
    const data = await api(path, {
      method: "POST",
      body: JSON.stringify({ email: $("email").value, password: $("password").value }),
    });
    storeTokens(data);
    $("session").textContent = data.user.email;
    setAuthMessage("Signed in.", true);
    await loadProjects();
  } catch (error) {
    setAuthMessage(error.message);
  }
}

function setAuthMessage(message, success = false) {
  $("auth-message").textContent = message;
  $("auth-message").classList.toggle("success", success);
}

async function bootstrapDemo() {
  const org = await api("/api/organizations", {
    method: "POST",
    body: JSON.stringify({ name: "Demo Org" }),
  });
  const project = await api("/api/projects", {
    method: "POST",
    body: JSON.stringify({ organization_id: org.organization.id, name: "Scheduler Demo" }),
  });
  currentProject = project.project.id;
  localStorage.setItem("scheduler_project", currentProject);
  await api(`/api/projects/${currentProject}/queues`, {
    method: "POST",
    body: JSON.stringify({ name: "default", concurrency_limit: 3, priority: 10 }),
  });
  await loadProjects();
}

async function loadProjects() {
  const me = await api("/api/me");
  $("session").textContent = me.user.email;
  const projects = await api("/api/projects");
  $("project-select").innerHTML = projects.items
    .map((project) => `<option value="${project.id}">${project.name}</option>`)
    .join("");
  if (!currentProject && projects.items[0]) currentProject = projects.items[0].id;
  $("project-select").value = currentProject;
  await refresh();
}

function switchView(view) {
  activeView = view;
  document.querySelectorAll("nav button").forEach((button) => button.classList.toggle("active", button.dataset.view === view));
  document.querySelectorAll(".view").forEach((section) => section.classList.toggle("active", section.id === view));
  $("view-title").textContent = view[0].toUpperCase() + view.slice(1);
  refresh();
}

async function refresh() {
  if (!token || !currentProject) return;
  await renderQueues();
  if (activeView === "health" || activeView === "workers") await renderMetrics();
  if (activeView === "jobs") await renderJobs();
}

async function renderQueues() {
  const data = await api(`/api/projects/${currentProject}/queues`);
  queues = data.items;
  $("job-queue").innerHTML = queues.map((queue) => `<option value="${queue.id}">${queue.name}</option>`).join("");
  $("queue-list").innerHTML = queues.length
    ? queues
    .map(
      (queue) => `
      <div class="row">
        <div><strong>${queue.name}</strong><br><small>${queue.id}</small></div>
        <div><small>Concurrency</small><br><strong>${queue.concurrency_limit}</strong></div>
        <div><small>Pending</small><br><strong>${queue.pending_jobs || 0}</strong></div>
        <div><small>Dead</small><br><strong>${queue.dead_jobs || 0}</strong></div>
        <button onclick="toggleQueue('${queue.id}', ${queue.paused ? "false" : "true"})">${queue.paused ? "Resume" : "Pause"}</button>
      </div>`
    )
    .join("")
    : `<div class="row"><div><strong>No queues yet</strong><br><small>Create a queue to start accepting jobs.</small></div></div>`;
}

async function renderMetrics() {
  const metrics = await api(`/api/projects/${currentProject}/metrics`);
  renderSummaryCards(metrics.summary);
  drawThroughputChart(metrics.throughput);
  drawStatusChart(metrics.jobs_by_status);
  drawQueueDepthChart(metrics.queue_depth);
  drawWorkerStatusChart(metrics.summary.worker_health);
  $("throughput").innerHTML = metrics.throughput.length
    ? metrics.throughput
        .map((item) => `<div class="row"><div><strong>${item.queue}</strong><br><small>${item.completed_last_hour} completed in last hour</small></div></div>`)
        .join("")
    : `<div class="row"><div><strong>No throughput yet</strong><br><small>Completed jobs will appear here.</small></div></div>`;
  $("worker-list").innerHTML = metrics.workers.length
    ? metrics.workers
    .map(
      (worker) => `
      <div class="row">
        <div><strong>${worker.id}</strong><br><small>${worker.hostname}</small></div>
        <span class="status ${worker.status}">${worker.status}</span>
        <div><small>Last seen</small><br><strong>${worker.last_seen_at}</strong></div>
        <div><small>Queues</small><br><strong>${worker.queues}</strong></div>
        <span></span>
      </div>`
    )
    .join("")
    : `<div class="row"><div><strong>No workers online</strong><br><small>Start a worker process to execute jobs.</small></div></div>`;
}

function renderSummaryCards(summary) {
  const workerHealth = summary.worker_health || { healthy: 0, total: 0 };
  const cards = [
    ["Completed jobs", summary.completed_jobs, "Finished successfully"],
    ["Running jobs", summary.running_jobs, "Claimed or executing"],
    ["Average execution", formatDuration(summary.average_execution_ms), "Completed attempts"],
    ["Retries", summary.retries, "Retry history events"],
    ["Dead jobs", summary.dead_jobs, "Moved to DLQ"],
    ["Queue length", summary.queue_length, "Queued or scheduled"],
    ["Worker health", `${workerHealth.healthy}/${workerHealth.total}`, "Healthy workers"],
  ];
  $("summary-cards").innerHTML = cards
    .map(
      ([label, value, helper]) => `
      <div class="metric">
        <small>${label}</small>
        <strong>${value}</strong>
        <span class="trend">${helper}</span>
      </div>`
    )
    .join("");
}

function drawStatusChart(items) {
  const labels = items.map((item) => item.status);
  const values = items.map((item) => Number(item.count));
  drawBarChart($("status-chart"), labels, values, ["#2563eb", "#0f8f62", "#b7791f", "#c2413a", "#6b7280"]);
}

function drawThroughputChart(items) {
  const labels = items.map((item) => item.queue);
  const values = items.map((item) => Number(item.completed_last_hour || 0));
  drawBarChart($("throughput-chart"), labels, values, ["#2563eb", "#33c2a1", "#8b5cf6"]);
}

function drawQueueDepthChart(items) {
  const labels = items.map((item) => item.queue);
  const values = items.map((item) => Number(item.pending || 0) + Number(item.running || 0));
  drawBarChart($("queue-depth-chart"), labels, values, ["#33c2a1", "#2563eb"]);
}

function drawWorkerStatusChart(workerHealth) {
  const health = workerHealth || { healthy: 0, unhealthy: 0 };
  drawBarChart($("worker-status-chart"), ["healthy", "unhealthy"], [health.healthy || 0, health.unhealthy || 0], [
    "#0f8f62",
    "#c2413a",
  ]);
}

function drawBarChart(canvas, labels, values, colors) {
  const ctx = canvas.getContext("2d");
  const width = canvas.width;
  const height = canvas.height;
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = "#f8fafc";
  ctx.fillRect(0, 0, width, height);
  const max = Math.max(...values, 1);
  const left = 42;
  const bottom = height - 42;
  const chartWidth = width - 68;
  const chartHeight = height - 72;
  ctx.strokeStyle = "#dce5ef";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(left, 20);
  ctx.lineTo(left, bottom);
  ctx.lineTo(width - 18, bottom);
  ctx.stroke();
  if (!values.length) {
    ctx.fillStyle = "#65748b";
    ctx.font = "14px Segoe UI, Arial";
    ctx.fillText("No data yet", left + 10, 72);
    return;
  }
  const gap = 12;
  const barWidth = Math.max(28, (chartWidth - gap * (values.length - 1)) / values.length);
  values.forEach((value, index) => {
    const barHeight = Math.round((value / max) * chartHeight);
    const x = left + index * (barWidth + gap);
    const y = bottom - barHeight;
    ctx.fillStyle = colors[index % colors.length];
    roundRect(ctx, x, y, barWidth, barHeight, 6);
    ctx.fill();
    ctx.fillStyle = "#172033";
    ctx.font = "700 13px Segoe UI, Arial";
    ctx.fillText(String(value), x, Math.max(16, y - 8));
    ctx.fillStyle = "#65748b";
    ctx.font = "12px Segoe UI, Arial";
    ctx.fillText(trimLabel(labels[index]), x, bottom + 20);
  });
}

function clearChart(canvas) {
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
}

function roundRect(ctx, x, y, width, height, radius) {
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.lineTo(x + width - radius, y);
  ctx.quadraticCurveTo(x + width, y, x + width, y + radius);
  ctx.lineTo(x + width, y + height - radius);
  ctx.quadraticCurveTo(x + width, y + height, x + width - radius, y + height);
  ctx.lineTo(x + radius, y + height);
  ctx.quadraticCurveTo(x, y + height, x, y + height - radius);
  ctx.lineTo(x, y + radius);
  ctx.quadraticCurveTo(x, y, x + radius, y);
}

function formatDuration(ms) {
  if (!ms) return "0 ms";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

function trimLabel(value) {
  const text = String(value || "");
  return text.length > 12 ? `${text.slice(0, 11)}...` : text;
}

async function renderJobs() {
  const queueId = $("job-queue").value || queues[0]?.id;
  if (!queueId) return;
  const status = $("job-filter").value;
  const data = await api(`/api/queues/${queueId}/jobs${status ? `?status=${status}` : ""}`);
  $("job-list").innerHTML = data.items.length
    ? data.items
    .map(
      (job) => `
      <div class="row">
        <div><strong>${job.type}</strong><br><small>${job.id}</small></div>
        <span class="status ${job.status}">${job.status}</span>
        <div><small>Attempts</small><br><strong>${job.attempts}/${job.max_attempts}</strong></div>
        <div><small>Run at</small><br><strong>${job.run_at}</strong></div>
        <button onclick="showJob('${job.id}')">Inspect</button>
      </div>`
    )
    .join("")
    : `<div class="row"><div><strong>No jobs found</strong><br><small>Enqueue a job or change the status filter.</small></div></div>`;
}

async function createQueue(event) {
  event.preventDefault();
  const form = new FormData(event.target);
  await api(`/api/projects/${currentProject}/queues`, {
    method: "POST",
    body: JSON.stringify(Object.fromEntries(form.entries())),
  });
  event.target.reset();
  await refresh();
}

async function enqueueJob(event) {
  event.preventDefault();
  const form = new FormData(event.target);
  const queueId = form.get("queue_id");
  const body = {
    type: form.get("type"),
    payload: JSON.parse(form.get("payload") || "{}"),
  };
  if (form.get("delay_seconds")) body.delay_seconds = Number(form.get("delay_seconds"));
  await api(`/api/queues/${queueId}/jobs`, { method: "POST", body: JSON.stringify(body) });
  await renderJobs();
}

async function showJob(jobId) {
  const data = await api(`/api/jobs/${jobId}`);
  $("job-detail").textContent = JSON.stringify(data, null, 2);
}

async function toggleQueue(queueId, paused) {
  await api(`/api/queues/${queueId}/${paused ? "pause" : "resume"}`, { method: "PATCH", body: "{}" });
  await refresh();
}

bind();
if (token) loadProjects().catch((error) => ($("session").textContent = error.message));
if (token) $("logout").hidden = false;
setInterval(refresh, 5000);
