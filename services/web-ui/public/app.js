const state = {
  datasets: [],
  algorithms: [],
  evaluations: [],
  events: [],
  threshold: 0.78,
};

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function showToast(message, isError = false) {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.className = `toast ${isError ? "toast-err" : "toast-ok"}`;
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => {
    el.className = "toast hidden";
  }, 4500);
}

async function fetchJson(url, options = {}) {
  const resp = await fetch(url, options);
  if (resp.status === 204) return null;
  const text = await resp.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }
  if (!resp.ok) {
    throw new Error((data && data.detail) || `Erreur HTTP ${resp.status}`);
  }
  return data;
}

function setPill(id, label, ok) {
  const el = document.getElementById(id);
  el.textContent = label;
  el.className = `pill ${ok ? "pill-ok" : "pill-err"}`;
}

async function checkHealth() {
  try {
    await fetchJson("/api/health");
    setPill("pill-api", "dataset-api : OK", true);
  } catch {
    setPill("pill-api", "dataset-api : KO", false);
  }

  try {
    state.algorithms = await fetchJson("/api/algorithms");
    setPill("pill-grpc", `eval-service gRPC : OK (${state.algorithms.length} algos)`, true);
    populateAlgorithmSelect();
  } catch {
    setPill("pill-grpc", "eval-service gRPC : KO", false);
  }

  try {
    const h = await fetchJson("/events/health");
    const redisTxt = h.redis_connected ? "Redis OK" : "Redis deconnecte";
    setPill("pill-events", `alert-service : ${redisTxt}`, Boolean(h.redis_connected));
  } catch {
    setPill("pill-events", "alert-service : KO", false);
  }
}

async function loadDatasets() {
  state.datasets = await fetchJson("/api/datasets");
  renderDatasets();
  populateDatasetSelect();
  updateKpis();
}

function renderDatasets() {
  const tbody = document.getElementById("datasets-tbody");
  if (!state.datasets.length) {
    tbody.innerHTML = '<tr><td colspan="5" class="empty">Aucun dataset. Cliquez sur "Charger datasets exemples" ou importez un CSV.</td></tr>';
    return;
  }

  tbody.innerHTML = state.datasets.map((ds) => `
    <tr>
      <td>
        <strong>${escapeHtml(ds.name)}</strong>
        ${ds.description ? `<div class="kpi-hint">${escapeHtml(ds.description)}</div>` : ""}
      </td>
      <td><span class="badge ${ds.task_type === "classification" ? "badge-class" : "badge-reg"}">${escapeHtml(ds.task_type)}</span></td>
      <td class="mono">${escapeHtml(ds.target_column)}</td>
      <td class="mono">${ds.n_rows} x ${ds.n_cols}</td>
      <td>
        <div class="actions">
          <button class="btn btn-ghost btn-sm" data-action="preview" data-id="${ds.id}" type="button">Apercu</button>
          <button class="btn btn-danger" data-action="delete" data-id="${ds.id}" type="button">Supprimer</button>
        </div>
      </td>
    </tr>
  `).join("");
}

function populateDatasetSelect() {
  const sel = document.getElementById("eval-dataset");
  const prev = sel.value;
  if (!state.datasets.length) {
    sel.innerHTML = '<option value="">Aucun dataset disponible</option>';
    populateAlgorithmSelect();
    return;
  }
  sel.innerHTML = state.datasets
    .map((ds) => `<option value="${ds.id}">${escapeHtml(ds.name)} (${escapeHtml(ds.task_type)})</option>`)
    .join("");
  if (prev && state.datasets.some((d) => String(d.id) === prev)) {
    sel.value = prev;
  }
  populateAlgorithmSelect();
}

function populateAlgorithmSelect() {
  const dsId = Number(document.getElementById("eval-dataset").value);
  const ds = state.datasets.find((d) => d.id === dsId);
  const algoSelect = document.getElementById("eval-algo");
  const matching = ds
    ? state.algorithms.filter((a) => a.task_type === ds.task_type)
    : state.algorithms;

  if (!matching.length) {
    algoSelect.innerHTML = '<option value="">Aucun algorithme disponible</option>';
    return;
  }
  algoSelect.innerHTML = matching
    .map((a) => `<option value="${escapeHtml(a.name)}">${escapeHtml(a.label)}</option>`)
    .join("");
}

async function loadEvaluations() {
  state.evaluations = await fetchJson("/api/evaluations");
  renderEvaluations();
  updateKpis();
}

function renderEvaluations() {
  const tbody = document.getElementById("evals-tbody");
  const chart = document.getElementById("eval-chart");

  if (!state.evaluations.length) {
    chart.innerHTML = "";
    tbody.innerHTML = '<tr><td colspan="8" class="empty">Aucune evaluation lancee.</td></tr>';
    return;
  }

  chart.innerHTML = state.evaluations.slice(0, 8).map((ev) => {
    const pct = Math.max(0, Math.min(100, Math.round(ev.primary_score * 100)));
    const isLow = ev.primary_score < state.threshold;
    return `
      <div class="bar-row">
        <span class="mono">${escapeHtml(ev.dataset_name)} / ${escapeHtml(ev.algorithm)}</span>
        <div class="bar-track"><div class="bar-fill ${isLow ? "low" : ""}" style="width: ${pct}%"></div></div>
        <strong class="mono">${ev.primary_score.toFixed(4)}</strong>
      </div>
    `;
  }).join("");

  tbody.innerHTML = state.evaluations.map((ev) => {
    const isLow = ev.primary_score < state.threshold;
    return `
      <tr>
        <td class="mono">#${ev.id}</td>
        <td><strong>${escapeHtml(ev.dataset_name)}</strong></td>
        <td class="mono">${escapeHtml(ev.algorithm)}</td>
        <td class="mono">${escapeHtml(ev.primary_metric)}</td>
        <td><span class="badge ${isLow ? "badge-alert" : "badge-ok"} mono">${ev.primary_score.toFixed(4)}</span></td>
        <td class="mono">${ev.train_samples} / ${ev.test_samples}</td>
        <td class="mono">${ev.duration_ms.toFixed(1)} ms</td>
        <td>
          <div class="actions">
            <button class="btn btn-ghost btn-sm" data-action="inspect" data-id="${ev.id}" type="button">Details</button>
            <a class="btn btn-secondary btn-sm" href="/api/evaluations/${ev.id}/report" download>JSON</a>
          </div>
        </td>
      </tr>
    `;
  }).join("");
}

function renderEvaluationDetail(ev) {
  const body = document.getElementById("eval-detail-body");
  const dl = document.getElementById("btn-download-report");
  dl.href = `/api/evaluations/${ev.id}/report`;
  dl.classList.remove("hidden");

  const isLow = ev.primary_score < state.threshold;
  const metricsHtml = Object.entries(ev.metrics).map(([k, v]) => `
    <div class="metric-box">
      <span>${escapeHtml(k)}</span>
      <strong>${Number(v).toFixed(4)}</strong>
    </div>
  `).join("");

  let cmHtml = "";
  if (ev.confusion_matrix && ev.confusion_matrix.length) {
    const flatMax = Math.max(1, ...ev.confusion_matrix.flat());
    const headerCells = ev.labels.map((l) => `<th>Pred ${escapeHtml(l)}</th>`).join("");
    const bodyRows = ev.confusion_matrix.map((row, rIdx) => {
      const cells = row.map((val) => {
        const alpha = (0.08 + 0.52 * (val / flatMax)).toFixed(2);
        return `<td class="mono" style="background: rgba(29, 78, 216, ${alpha})">${val}</td>`;
      }).join("");
      return `<tr><th>Reel ${escapeHtml(ev.labels[rIdx] ?? rIdx)}</th>${cells}</tr>`;
    }).join("");
    cmHtml = `
      <div>
        <strong>Matrice de confusion</strong>
        <table class="cm-table">
          <thead><tr><th></th>${headerCells}</tr></thead>
          <tbody>${bodyRows}</tbody>
        </table>
      </div>
    `;
  }

  body.className = "";
  body.innerHTML = `
    <div class="card-header" style="margin-bottom: 8px;">
      <div>
        <strong>${escapeHtml(ev.dataset_name)}</strong> &mdash; <code>${escapeHtml(ev.algorithm)}</code>
        <div class="kpi-hint">Train: ${ev.train_samples} | Test: ${ev.test_samples} | Duree gRPC: ${ev.duration_ms.toFixed(1)} ms</div>
      </div>
      <span class="badge ${isLow ? "badge-alert" : "badge-ok"} mono">
        ${escapeHtml(ev.primary_metric)} = ${ev.primary_score.toFixed(4)} ${isLow ? "(sous seuil)" : "(conforme)"}
      </span>
    </div>
    <div class="metrics-grid">${metricsHtml}</div>
    ${cmHtml}
  `;
}

async function loadEvents() {
  const severity = document.getElementById("event-filter").value;
  const url = severity ? `/events?severity=${encodeURIComponent(severity)}&limit=80` : "/events?limit=80";
  const [events, stats] = await Promise.all([
    fetchJson(url),
    fetchJson("/events/stats"),
  ]);
  state.events = events;
  if (typeof stats.score_threshold === "number") {
    state.threshold = stats.score_threshold;
    document.getElementById("kpi-threshold").textContent = `Seuil Redis : ${stats.score_threshold.toFixed(2)}`;
  }
  document.getElementById("kpi-alerts").textContent = String((stats.by_severity && stats.by_severity.alert) || 0);
  renderEvents();
}

function renderEvents() {
  const tbody = document.getElementById("events-tbody");
  if (!state.events.length) {
    tbody.innerHTML = '<tr><td colspan="5" class="empty">Aucun evenement enregistre.</td></tr>';
    return;
  }
  tbody.innerHTML = state.events.map((ev) => {
    const dt = new Date(ev.created_at).toISOString().replace("T", " ").slice(0, 19);
    const badgeCls = ev.severity === "alert" ? "badge-alert" : ev.severity === "warning" ? "badge-warning" : "badge-info";
    return `
      <tr>
        <td class="mono">${escapeHtml(dt)}</td>
        <td><span class="badge ${badgeCls}">${escapeHtml(ev.severity.toUpperCase())}</span></td>
        <td class="mono">${escapeHtml(ev.event_type)}</td>
        <td class="mono">${escapeHtml(ev.source)}</td>
        <td>${escapeHtml(ev.message)}</td>
      </tr>
    `;
  }).join("");
}

function updateKpis() {
  document.getElementById("kpi-datasets").textContent = String(state.datasets.length);
  document.getElementById("kpi-evals").textContent = String(state.evaluations.length);

  if (state.evaluations.length) {
    const best = state.evaluations.reduce((acc, cur) => (cur.primary_score > acc.primary_score ? cur : acc));
    document.getElementById("kpi-best").textContent = best.primary_score.toFixed(4);
    document.getElementById("kpi-best-algo").textContent = `${best.dataset_name} (${best.algorithm})`;
  } else {
    document.getElementById("kpi-best").textContent = "--";
    document.getElementById("kpi-best-algo").textContent = "Aucun run";
  }
}

async function openPreview(datasetId) {
  try {
    const data = await fetchJson(`/api/datasets/${datasetId}/preview?limit=8`);
    document.getElementById("preview-title").textContent = `Apercu CSV : ${data.name} (8 premieres lignes)`;
    const thead = `<thead><tr>${data.columns.map((c) => `<th>${escapeHtml(c)}</th>`).join("")}</tr></thead>`;
    const tbody = `<tbody>${data.rows.map((r) => `<tr>${data.columns.map((c) => `<td class="mono">${escapeHtml(r[c])}</td>`).join("")}</tr>`).join("")}</tbody>`;
    document.getElementById("preview-table").innerHTML = thead + tbody;
    document.getElementById("preview-card").classList.remove("hidden");
  } catch (err) {
    showToast(err.message, true);
  }
}

function bindEvents() {
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`panel-${btn.dataset.tab}`).classList.add("active");
    });
  });

  document.getElementById("btn-seed").addEventListener("click", async () => {
    try {
      await fetchJson("/api/datasets/seed", { method: "POST" });
      showToast("Datasets exemples charges et evenements emis vers Redis.");
      await loadDatasets();
      setTimeout(() => loadEvents().catch(() => {}), 500);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("upload-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const formData = new FormData(e.target);
    try {
      const created = await fetchJson("/api/datasets", { method: "POST", body: formData });
      showToast(`Dataset '${created.name}' enregistre (${created.n_rows} lignes).`);
      e.target.reset();
      await loadDatasets();
      setTimeout(() => loadEvents().catch(() => {}), 500);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("datasets-tbody").addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const id = Number(btn.dataset.id);
    if (btn.dataset.action === "preview") {
      await openPreview(id);
    } else if (btn.dataset.action === "delete") {
      try {
        await fetchJson(`/api/datasets/${id}`, { method: "DELETE" });
        showToast("Dataset supprime.");
        await Promise.all([loadDatasets(), loadEvaluations()]);
        setTimeout(() => loadEvents().catch(() => {}), 500);
      } catch (err) {
        showToast(err.message, true);
      }
    }
  });

  document.getElementById("btn-close-preview").addEventListener("click", () => {
    document.getElementById("preview-card").classList.add("hidden");
  });

  document.getElementById("eval-dataset").addEventListener("change", populateAlgorithmSelect);

  document.getElementById("eval-test-size").addEventListener("input", (e) => {
    document.getElementById("test-size-val").textContent = `${Math.round(Number(e.target.value) * 100)}%`;
  });

  document.getElementById("eval-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const dsId = Number(document.getElementById("eval-dataset").value);
    const algorithm = document.getElementById("eval-algo").value;
    if (!dsId || !algorithm) {
      showToast("Selectionnez un dataset et un algorithme.", true);
      return;
    }
    const runBtn = document.getElementById("btn-run-eval");
    runBtn.disabled = true;
    runBtn.textContent = "Calcul gRPC en cours...";
    try {
      const ev = await fetchJson("/api/evaluations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          dataset_id: dsId,
          algorithm,
          test_size: Number(document.getElementById("eval-test-size").value),
          random_state: Number(document.getElementById("eval-seed").value),
        }),
      });
      renderEvaluationDetail(ev);
      showToast(`Evaluation #${ev.id} terminee : ${ev.primary_metric} = ${ev.primary_score.toFixed(4)}`);
      await loadEvaluations();
      setTimeout(() => loadEvents().catch(() => {}), 600);
    } catch (err) {
      showToast(err.message, true);
    } finally {
      runBtn.disabled = false;
      runBtn.textContent = "Lancer l'evaluation gRPC";
    }
  });

  document.getElementById("evals-tbody").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-action='inspect']");
    if (!btn) return;
    const ev = state.evaluations.find((x) => x.id === Number(btn.dataset.id));
    if (ev) renderEvaluationDetail(ev);
  });

  document.getElementById("event-filter").addEventListener("change", () => loadEvents().catch(() => {}));
  document.getElementById("btn-refresh-datasets").addEventListener("click", () => loadDatasets().catch((e) => showToast(e.message, true)));
  document.getElementById("btn-refresh-evals").addEventListener("click", () => loadEvaluations().catch((e) => showToast(e.message, true)));
  document.getElementById("btn-refresh-events").addEventListener("click", () => loadEvents().catch((e) => showToast(e.message, true)));
}

async function init() {
  bindEvents();
  await checkHealth();
  await Promise.allSettled([loadDatasets(), loadEvaluations(), loadEvents()]);
}

init();
