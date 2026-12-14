const moneyFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const state = {
  matches: [],
  bankRows: [],
  summary: null,
  audit: [],
  filterStatus: "ALL",
  search: "",
  sort: { key: null, direction: "asc" },
  expanded: new Set(),
  delta: { alerts: [], events: [] },
  rag: null,
  activeView: "reconciliation",
};

const rendered = {
  reconciliation: false,
  delta: false,
};

function byId(id) {
  return document.getElementById(id);
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function formatMoney(value) {
  const numeric = Number(value);
  if (Number.isNaN(numeric)) {
    return escapeHtml(value);
  }
  return moneyFormatter.format(numeric);
}

function formatTime(value) {
  const text = String(value || "");
  if (!text) {
    return "-";
  }
  return escapeHtml(text.replace("T", " ").replace("Z", "").slice(0, 19));
}

function badge(status) {
  const classes = {
    AUTO_RECONCILED: "badge-green",
    APPROVED: "badge-green",
    VERIFIED: "badge-green",
    PENDING_HUMAN_APPROVAL: "badge-amber",
    LATE_ARRIVAL: "badge-amber",
    ESCALATED_TO_HUMAN: "badge-red",
    REJECTED: "badge-red",
    UNMATCHED: "badge-red",
  };
  const cssClass = classes[status] || "badge-muted";
  return `<span class="badge ${cssClass}">${escapeHtml(status)}</span>`;
}

async function requestJson(url, options) {
  const response = await fetch(url, options);
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json") ? await response.json() : null;
  if (!response.ok) {
    const detail = payload && payload.detail ? payload.detail : response.statusText;
    throw new Error(`${response.status} ${detail}`);
  }
  return payload;
}

function toast(message, kind) {
  const host = byId("toasts");
  const node = document.createElement("div");
  node.className = `toast toast-${kind || "info"}`;
  node.textContent = message;
  host.appendChild(node);
  window.setTimeout(() => node.remove(), 3600);
}

function emptyRow(colspan, message, isError) {
  const className = isError ? "empty empty-error" : "empty";
  return `<tr><td colspan="${colspan}"><div class="${className}">${escapeHtml(message)}</div></td></tr>`;
}

function setActiveView(name) {
  state.activeView = name;
  document.querySelectorAll(".tab").forEach((tab) => {
    const active = tab.dataset.view === name;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-selected", String(active));
  });
  document.querySelectorAll(".view").forEach((view) => {
    const active = view.id === `view-${name}`;
    view.classList.toggle("is-active", active);
    view.hidden = !active;
  });
  if (name === "reconciliation" && !rendered.reconciliation) {
    loadReconciliation();
  }
  if (name === "delta" && !rendered.delta) {
    loadDeltaState();
  }
}

function setupTabs() {
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => setActiveView(tab.dataset.view));
  });
}

async function loadReconciliation() {
  try {
    const payload = await requestJson("/api/reconciliation");
    state.matches = payload.matches;
    state.bankRows = payload.bank_rows || [];
    state.summary = payload.ledger_summary;
    state.audit = payload.audit_log || [];
    rendered.reconciliation = true;
    renderReconciliationKpis();
    renderReconciliationRows();
    renderAuditLog();
  } catch (error) {
    byId("recon-kpis").innerHTML = "";
    byId("recon-body").innerHTML = emptyRow(8, `Reconciliation unavailable: ${error.message}`, true);
  }
}

function renderReconciliationKpis() {
  const summary = state.summary;
  if (!summary) {
    byId("recon-kpis").innerHTML = "";
    return;
  }
  byId("recon-kpis").innerHTML = `
    <div class="kpi"><span class="kpi-label">Ledger entries</span><span class="kpi-value">${summary.ledger_count}</span></div>
    <div class="kpi"><span class="kpi-label">Expected</span><span class="kpi-value">${formatMoney(summary.total_expected)}</span></div>
    <div class="kpi"><span class="kpi-label">Auto reconciled</span><span class="kpi-value">${summary.auto_reconciled_count}</span></div>
    <div class="kpi"><span class="kpi-label">Pending human</span><span class="kpi-value">${summary.pending_human_count}</span></div>
  `;
}

function visibleMatches() {
  const rowsById = new Map(state.bankRows.map((row) => [row.bank_tx_id, row]));
  const term = state.search.trim().toLowerCase();
  let matches = state.matches.filter((match) => {
    if (state.filterStatus !== "ALL" && match.status !== state.filterStatus) {
      return false;
    }
    if (!term) {
      return true;
    }
    const bankRow = rowsById.get(match.bank_tx_id) || {};
    const haystack = [
      match.bank_tx_id,
      match.match_type,
      match.status,
      match.reason,
      bankRow.narration,
      bankRow.rail,
      ...(match.matched_ledger_ids || []),
    ]
      .join(" ")
      .toLowerCase();
    return haystack.includes(term);
  });
  if (state.sort.key) {
    const direction = state.sort.direction === "asc" ? 1 : -1;
    matches = matches.slice().sort((left, right) => {
      const leftValue = state.sort.key === "amount"
        ? Number((rowsById.get(left.bank_tx_id) || {}).amount || 0)
        : Number(left.variance_amount);
      const rightValue = state.sort.key === "amount"
        ? Number((rowsById.get(right.bank_tx_id) || {}).amount || 0)
        : Number(right.variance_amount);
      return (leftValue - rightValue) * direction;
    });
  }
  return { matches, rowsById };
}

function renderReconciliationRows() {
  const body = byId("recon-body");
  const { matches, rowsById } = visibleMatches();
  updateSortMarks();

  if (!matches.length) {
    body.innerHTML = emptyRow(8, state.matches.length ? "No rows match the current filter." : "No reconciliation records.", false);
    return;
  }

  body.innerHTML = matches
    .map((match) => {
      const bankRow = rowsById.get(match.bank_tx_id) || {};
      const isExpanded = state.expanded.has(match.bank_tx_id);
      const isPending = match.status === "PENDING_HUMAN_APPROVAL";
      const actions = isPending
        ? `<div class="row-actions">
             <button class="link-btn link-approve" data-decision="APPROVED" data-id="${escapeHtml(match.bank_tx_id)}" type="button">Approve</button>
             <button class="link-btn link-reject" data-decision="REJECTED" data-id="${escapeHtml(match.bank_tx_id)}" type="button">Reject</button>
           </div>`
        : `<span class="resolved-mark">-</span>`;
      const row = `<tr data-id="${escapeHtml(match.bank_tx_id)}" class="row-main">
        <td>${escapeHtml(match.bank_tx_id)}</td>
        <td>${escapeHtml(bankRow.rail || "-")}</td>
        <td>${escapeHtml(bankRow.narration || "-")}</td>
        <td class="num">${formatMoney(bankRow.amount || "0")}</td>
        <td>${escapeHtml(match.match_type)}</td>
        <td class="num">${formatMoney(match.variance_amount)}</td>
        <td>${badge(match.status)}</td>
        <td>${actions}</td>
      </tr>`;
      const detail = isExpanded
        ? `<tr class="detail-row"><td colspan="8">
             <div class="detail-grid">
               <div class="detail-item"><span class="detail-label">Reason</span><span class="detail-value">${escapeHtml(match.reason)}</span></div>
               <div class="detail-item"><span class="detail-label">Matched ledger IDs</span><span class="detail-value">${escapeHtml((match.matched_ledger_ids || []).join(", ") || "none")}</span></div>
               <div class="detail-item"><span class="detail-label">Confidence</span><span class="detail-value">${escapeHtml(match.confidence)}</span></div>
             </div>
           </td></tr>`
        : "";
      return row + detail;
    })
    .join("");
}

function updateSortMarks() {
  document.querySelectorAll("th.sortable").forEach((header) => {
    const mark = header.querySelector(".sort-mark");
    if (!mark) {
      return;
    }
    if (header.dataset.sort === state.sort.key) {
      mark.textContent = state.sort.direction === "asc" ? "↑" : "↓";
    } else {
      mark.textContent = "";
    }
  });
}

function renderAuditLog() {
  const host = byId("recon-audit");
  byId("audit-count").textContent = `${state.audit.length} ${state.audit.length === 1 ? "entry" : "entries"}`;
  if (!state.audit.length) {
    host.innerHTML = `<div class="empty">No human decisions recorded.</div>`;
    return;
  }
  host.innerHTML = state.audit
    .slice()
    .reverse()
    .map(
      (entry) => `<div class="audit-item">
        <span class="audit-time">${formatTime(entry.decided_at)}</span>
        <span class="audit-ids">${escapeHtml(entry.bank_tx_id)}</span>
        <span>${escapeHtml(entry.previous_status)} -> ${escapeHtml(entry.new_status)}</span>
      </div>`
    )
    .join("");
}

async function submitDecision(bankTxId, decision, row) {
  row.classList.add("row-busy");
  row.querySelectorAll("button").forEach((button) => {
    button.disabled = true;
  });
  try {
    await requestJson(`/api/reconciliation/${encodeURIComponent(bankTxId)}/decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision }),
    });
    toast(`${bankTxId} -> ${decision}`, decision === "APPROVED" ? "ok" : "warn");
    await loadReconciliation();
  } catch (error) {
    toast(`Decision failed: ${error.message}`, "error");
    row.classList.remove("row-busy");
    row.querySelectorAll("button").forEach((button) => {
      button.disabled = false;
    });
  }
}

function setupReconciliationEvents() {
  const body = byId("recon-body");

  body.addEventListener("click", (event) => {
    const decisionButton = event.target.closest("button[data-decision]");
    if (decisionButton) {
      const row = decisionButton.closest("tr");
      submitDecision(decisionButton.dataset.id, decisionButton.dataset.decision, row);
      return;
    }
    const row = event.target.closest("tr.row-main");
    if (!row) {
      return;
    }
    const id = row.dataset.id;
    if (state.expanded.has(id)) {
      state.expanded.delete(id);
    } else {
      state.expanded.add(id);
    }
    renderReconciliationRows();
  });

  document.querySelectorAll("th.sortable").forEach((header) => {
    header.addEventListener("click", () => {
      const key = header.dataset.sort;
      if (state.sort.key === key) {
        state.sort.direction = state.sort.direction === "asc" ? "desc" : "asc";
      } else {
        state.sort = { key, direction: "asc" };
      }
      renderReconciliationRows();
    });
  });

  byId("recon-search").addEventListener("input", (event) => {
    state.search = event.target.value;
    renderReconciliationRows();
  });

  byId("recon-filters").addEventListener("click", (event) => {
    const chip = event.target.closest("button[data-status]");
    if (!chip) {
      return;
    }
    state.filterStatus = chip.dataset.status;
    document.querySelectorAll("#recon-filters .chip").forEach((item) => {
      item.classList.toggle("is-active", item === chip);
    });
    renderReconciliationRows();
  });

  byId("recon-refresh").addEventListener("click", async () => {
    await loadReconciliation();
    toast("Reconciliation refreshed", "ok");
  });
}

async function loadDeltaState() {
  try {
    const payload = await requestJson("/api/delta/state");
    state.delta.alerts = payload.alerts;
    state.delta.events = payload.events;
    rendered.delta = true;
    renderDeltaKpis(payload);
    renderDeltaAlerts();
    renderDeltaEvents();
  } catch (error) {
    byId("delta-alerts").innerHTML = emptyRow(8, `Delta state unavailable: ${error.message}`, true);
    byId("delta-events").innerHTML = emptyRow(5, " ", false);
  }
}

function renderDeltaKpis(payload) {
  byId("delta-kpis").innerHTML = `
    <div class="kpi"><span class="kpi-label">Threshold</span><span class="kpi-value">${formatMoney(payload.threshold)}</span></div>
    <div class="kpi"><span class="kpi-label">Window</span><span class="kpi-value">${payload.window_hours}h</span></div>
    <div class="kpi"><span class="kpi-label">Alerts</span><span class="kpi-value">${payload.alerts.length}</span></div>
    <div class="kpi"><span class="kpi-label">Events</span><span class="kpi-value">${payload.events.length}</span></div>
  `;
}

function renderDeltaAlerts() {
  const body = byId("delta-alerts");
  const alerts = state.delta.alerts;
  byId("delta-alert-count").textContent = `${alerts.length} ${alerts.length === 1 ? "alert" : "alerts"}`;
  if (!alerts.length) {
    body.innerHTML = emptyRow(8, "No delta alerts emitted.", false);
    return;
  }
  body.innerHTML = alerts
    .map((alert) => {
      const newTotal = Number(alert.new_window_total);
      const threshold = Number(alert.threshold);
      const scale = Math.max(Number(alert.previous_window_total), newTotal, threshold, 1);
      const fill = Math.min((newTotal / scale) * 100, 100);
      const tick = Math.min((threshold / scale) * 100, 100);
      const over = newTotal > threshold;
      const rowClass = alert.is_late_arrival ? "row-main row-late" : "row-main";
      return `<tr class="${rowClass}">
        <td>${escapeHtml(alert.delta_id)}</td>
        <td>${escapeHtml(alert.account_id)}</td>
        <td class="num">${formatMoney(alert.previous_window_total)}</td>
        <td class="num">${formatMoney(alert.new_window_total)}</td>
        <td>
          <div class="mini-bar" role="img" aria-label="Window total ${escapeHtml(alert.new_window_total)} against threshold ${escapeHtml(alert.threshold)}">
            <span class="mini-track">
              <span class="mini-fill ${over ? "is-over" : ""}" style="--fill: ${fill}%"></span>
              <span class="mini-tick" style="--tick: ${tick}%"></span>
            </span>
          </div>
        </td>
        <td class="num">${formatMoney(alert.threshold)}</td>
        <td>${alert.is_late_arrival ? badge("LATE_ARRIVAL") : `<span class="badge badge-muted">On time</span>`}</td>
        <td>${escapeHtml(alert.triggering_event_key)}</td>
      </tr>`;
    })
    .join("");
}

function renderDeltaEvents() {
  const body = byId("delta-events");
  const events = state.delta.events;
  byId("delta-event-count").textContent = `${events.length} ${events.length === 1 ? "event" : "events"}`;
  if (!events.length) {
    body.innerHTML = emptyRow(5, "No events ingested.", false);
    return;
  }
  body.innerHTML = events
    .map(
      (event) => `<tr>
        <td>${escapeHtml(event.idempotency_key)}</td>
        <td>${escapeHtml(event.account_id)}</td>
        <td class="num">${formatMoney(event.amount)}</td>
        <td>${formatTime(event.event_timestamp)}</td>
        <td>${formatTime(event.received_timestamp)}</td>
      </tr>`
    )
    .join("");
}

function setDeltaMessage(text, kind) {
  const node = byId("delta-message");
  node.textContent = text;
  node.classList.remove("is-error", "is-ok", "is-warn");
  if (kind) {
    node.classList.add(`is-${kind}`);
  }
}

function readDeltaForm() {
  return {
    account: byId("delta-account").value.trim(),
    key: byId("delta-key").value.trim(),
    amount: byId("delta-amount").value.trim(),
    hours: byId("delta-hours").value.trim(),
  };
}

function fillDeltaForm(account, key, amount, hours) {
  byId("delta-account").value = account;
  byId("delta-key").value = key;
  byId("delta-amount").value = amount;
  byId("delta-hours").value = String(hours);
}

async function ingestDeltaEvent(input) {
  const hours = Number(input.hours);
  const amount = Number(input.amount);
  if (!input.account || !input.key) {
    throw new Error("Account ID and idempotency key are required");
  }
  if (!Number.isFinite(amount) || amount <= 0) {
    throw new Error("Amount must be a positive decimal");
  }
  if (!Number.isFinite(hours) || hours < 0) {
    throw new Error("Hours late must be zero or greater");
  }
  const now = new Date();
  const eventTime = new Date(now.getTime() - hours * 3600 * 1000);
  const payload = await requestJson("/api/delta/ingest", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      idempotency_key: input.key,
      account_id: input.account,
      amount: input.amount,
      event_timestamp: eventTime.toISOString(),
      received_timestamp: now.toISOString(),
    }),
  });
  if (!payload.accepted) {
    setDeltaMessage(`REJECTED | ${payload.reason}`, "warn");
    toast(`${payload.reason}`, "warn");
  } else if (payload.alert) {
    setDeltaMessage(`ACCEPTED | ${payload.reason} | ${payload.alert.delta_id}`, "ok");
    toast(`Alert emitted: ${payload.alert.delta_id}`, "ok");
  } else {
    setDeltaMessage(`ACCEPTED | ${payload.reason}`, "ok");
    toast(payload.reason, "ok");
  }
  await loadDeltaState();
}

function setupDeltaEvents() {
  byId("delta-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    setDeltaMessage("", null);
    try {
      await ingestDeltaEvent(readDeltaForm());
    } catch (error) {
      setDeltaMessage(error.message, "error");
      toast(error.message, "error");
    }
  });

  byId("preset-duplicate").addEventListener("click", async () => {
    fillDeltaForm("ACC-904", "EVT-904-003", "50000.00", 0);
    try {
      await ingestDeltaEvent({ account: "ACC-904", key: "EVT-904-003", amount: "50000.00", hours: "0" });
    } catch (error) {
      setDeltaMessage(error.message, "error");
    }
  });

  byId("preset-late").addEventListener("click", async () => {
    const key = `EVT-905-${Date.now()}`;
    fillDeltaForm("ACC-905", key, "210000.00", 8);
    try {
      await ingestDeltaEvent({ account: "ACC-905", key, amount: "210000.00", hours: "8" });
    } catch (error) {
      setDeltaMessage(error.message, "error");
    }
  });

  byId("delta-refresh").addEventListener("click", async () => {
    await loadDeltaState();
    toast("Delta state refreshed", "ok");
  });
}

async function runVerifier() {
  const button = byId("rag-run");
  const mode = byId("rag-mode").value;
  button.disabled = true;
  button.textContent = "Running...";
  byId("rag-output").innerHTML = `<div class="empty">Running verification...</div>`;
  try {
    const payload = await requestJson("/api/rag/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        alert_id: "ALERT-DEMO-001",
        alert_context: byId("rag-context").value,
        simulate_mode: mode,
      }),
    });
    state.rag = payload;
    renderRagResult(payload.result, mode, payload.retrieval ? payload.retrieval.chunks : []);
    toast(`Verifier ${payload.result.status} after ${payload.result.attempts} attempt(s)`, payload.result.status === "VERIFIED" ? "ok" : "error");
  } catch (error) {
    byId("rag-kpis").innerHTML = "";
    byId("rag-output").innerHTML = `<div class="empty empty-error">Verifier unavailable: ${escapeHtml(error.message)}</div>`;
    toast(error.message, "error");
  } finally {
    button.disabled = false;
    button.textContent = "Run Verifier";
  }
}

function renderRagResult(result, mode, chunks) {
  byId("rag-kpis").innerHTML = `
    <div class="kpi"><span class="kpi-label">Status</span><span class="kpi-value">${result.status === "VERIFIED" ? "Verified" : "Escalated"}</span></div>
    <div class="kpi"><span class="kpi-label">Attempts</span><span class="kpi-value">${result.attempts}</span></div>
    <div class="kpi"><span class="kpi-label">Mode</span><span class="kpi-value">${escapeHtml(mode)}</span></div>
  `;

  const parts = [];
  parts.push(`<div class="result-meta">
    <div class="result-meta-group">
      <span>Status ${badge(result.status)}</span>
      <span>Attempts <b>${result.attempts}</b></span>
      <span>Alert <b>${escapeHtml(result.alert_id)}</b></span>
    </div>
    <span>${escapeHtml(mode)}</span>
  </div>`);

  if (result.status === "ESCALATED_TO_HUMAN") {
    parts.push(`<div class="fail-banner">FAIL-CLOSED | Unverified explanation withheld. Routed to human review.</div>`);
  }

  if (result.summary) {
    parts.push(`<p class="result-summary">${escapeHtml(result.summary)}</p>`);
  }

  if (result.verified_claims && result.verified_claims.length) {
    parts.push(`<div class="subhead">Verified claims (${result.verified_claims.length})</div>`);
    result.verified_claims.forEach((claim, index) => {
      const threshold = claim.extracted_threshold === null || claim.extracted_threshold === undefined
        ? "none"
        : escapeHtml(claim.extracted_threshold);
      parts.push(`<div class="claim">
        <div class="claim-head">
          <span class="claim-ref">${escapeHtml(claim.doc_id)} / ${escapeHtml(claim.chunk_id)}</span>
          <span class="claim-threshold">threshold ${threshold}</span>
        </div>
        <div class="claim-body">
          <p class="claim-text">${escapeHtml(claim.claim_text)}</p>
          <pre class="quote">${escapeHtml(claim.exact_quote)}</pre>
          <div class="claim-foot">
            <button class="link-btn" data-copy-claim="${index}" type="button">Copy quote</button>
          </div>
        </div>
      </div>`);
    });
  }

  if (result.failures && result.failures.length) {
    parts.push(`<div class="subhead">Verification failures (${result.failures.length})</div>`);
    result.failures.forEach((failure) => {
      parts.push(`<div class="failure">
        <div class="failure-code">${escapeHtml(failure.error_code)} | claim ${failure.claim_index}</div>
        <p class="failure-detail">${escapeHtml(failure.detail)}</p>
      </div>`);
    });
  }

  if (chunks && chunks.length) {
    parts.push(`<details class="corpus">
      <summary>Policy corpus (${chunks.length} chunks)</summary>
      <div class="corpus-list">
        ${chunks
          .map(
            (chunk) => `<div class="corpus-item">
              <span>${escapeHtml(chunk.doc_id)}</span>
              <span>${escapeHtml(chunk.chunk_id)}</span>
              <span class="corpus-title">${escapeHtml(chunk.title)}</span>
            </div>`
          )
          .join("")}
      </div>
    </details>`);
  }

  byId("rag-output").innerHTML = parts.join("");
}

function setupRagEvents() {
  byId("rag-run").addEventListener("click", runVerifier);
  byId("rag-output").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-copy-claim]");
    if (!button || !state.rag) {
      return;
    }
    const index = Number(button.dataset.copyClaim);
    const claim = state.rag.result.verified_claims[index];
    if (!claim) {
      return;
    }
    try {
      await navigator.clipboard.writeText(claim.exact_quote);
      toast("Quote copied", "ok");
    } catch (error) {
      toast("Clipboard unavailable", "error");
    }
  });
}

function setupKeyboard() {
  document.addEventListener("keydown", (event) => {
    const tag = (event.target.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select" || event.target.isContentEditable) {
      return;
    }
    if (event.key === "1") {
      setActiveView("reconciliation");
    } else if (event.key === "2") {
      setActiveView("delta");
    } else if (event.key === "3") {
      setActiveView("rag");
    } else if (event.key.toLowerCase() === "r") {
      if (state.activeView === "reconciliation") {
        loadReconciliation();
      } else if (state.activeView === "delta") {
        loadDeltaState();
      }
    } else if (event.key === "Escape") {
      state.expanded.clear();
      if (state.activeView === "reconciliation") {
        renderReconciliationRows();
      }
    }
  });
}

function boot() {
  setupTabs();
  setupReconciliationEvents();
  setupDeltaEvents();
  setupRagEvents();
  setupKeyboard();
  loadReconciliation();
}

boot();
