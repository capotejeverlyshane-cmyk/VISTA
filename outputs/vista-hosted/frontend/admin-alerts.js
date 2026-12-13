/* ==================== ADMIN NOTIFICATIONS */
let lastAlertTotal = null;
let streamController;
let streamOffset;
let streamToken;
const alertsState = { offset: 0, items: [], loading: false, updating: false };
const alertDetailLabels = {
  operation: "Operation", stage: "Current stage", failed_stage: "Failed stage", error: "Error",
  started_at: "Started", finished_at: "Finished", elapsed_seconds: "Elapsed time",
  samples: "Total samples", intents: "Intents", training_samples: "Training samples",
  testing_samples: "Testing samples", classifier: "Classifier", best_model: "Best model",
  best_accuracy: "Accuracy", best_macro_f1: "Macro F1", best_weighted_f1: "Weighted F1",
  name: "User", email: "Email", phone: "Phone", provider: "Sign-in method", uid: "User ID",
  conversations: "Conversations cleared",
  query_id: "Query ID", confidence: "Confidence", intent: "Topic", language: "Language",
  email_status: "Email notification",
  added: "Added", updated: "Updated", removed: "Removed"
};

function formatAlertDetails(details) {
  const name = value => String(value).replace(/_/g, " ").replace(/\b\w/g, c => c.toUpperCase());
  const percent = value => `${(Number(value) * 100).toFixed(2)}%`;
  const { metrics = {}, results, ...fields } = details;
  const { all_results, ...summary } = metrics;
  const values = { ...fields, ...summary };
  const format = (key, value) => {
    if (Array.isArray(value)) return value.length ? value.join(", ") : "None";
    if (key.endsWith("_at")) return new Date(value).toLocaleString();
    if (key === "elapsed_seconds") return value >= 60 ? `${Math.floor(value / 60)}m ${Math.round(value % 60)}s` : `${value}s`;
    if (["best_accuracy", "best_macro_f1", "best_weighted_f1", "confidence"].includes(key)) return percent(value);
    if (["operation", "classifier", "best_model"].includes(key)) return name(value);
    return String(value);
  };
  const keys = [...Object.keys(alertDetailLabels), ...Object.keys(values).filter(key => !(key in alertDetailLabels))]
    .filter(key => Array.isArray(values[key]) || (values[key] !== null && values[key] !== undefined && values[key] !== "" && typeof values[key] !== "object"));
  const rows = keys.map(key => `<dt>${escapeHtml(alertDetailLabels[key] || name(key))}</dt><dd class="${key === "error" ? "alert-error" : ""}">${escapeHtml(format(key, values[key]))}</dd>`).join("");
  const classifiers = all_results || results;
  const table = classifiers ? `
    <table class="alert-results">
      <thead><tr><th>Classifier</th><th>Accuracy</th><th>Macro F1</th><th>Weighted F1</th></tr></thead>
      <tbody>${Object.entries(classifiers).map(([model, r]) => `<tr><td>${escapeHtml(name(model))}</td><td>${percent(r.accuracy)}</td><td>${percent(r.macro_f1)}</td><td>${percent(r.weighted_f1)}</td></tr>`).join("")}</tbody>
    </table>` : "";
  return `<dl class="alert-details">${rows}</dl>${table}`;
}

async function loadAlerts() {
  const status = document.getElementById("alertsStatus");
  const count = document.getElementById("alertsUnreadCount");
  if (!adminState.authenticated) {
    if (!document.getElementById("toastPreview").hidden) hideToast();
    document.getElementById("alertsPanel").hidden = true;
    document.getElementById("alertsBellBtn").setAttribute("aria-expanded", "false");
    document.getElementById("alertsList").replaceChildren();
    count.hidden = true;
    streamController?.abort();
    streamController = null;
    lastAlertTotal = null;
    alertsState.offset = 0;
    alertsState.items = [];
    return;
  }
  if (alertsState.loading || alertsState.updating) return;
  const token = sessionStorage.getItem("vista_admin_token");
  const offset = alertsState.offset;
  alertsState.loading = true;
  try {
    const res = await adminFetch(`${API_URL}/api/admin/alerts?offset=${offset}`, { cache: "no-store" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Unable to load notifications.");
    if (!adminState.authenticated || token !== sessionStorage.getItem("vista_admin_token") || offset !== alertsState.offset) return;
    renderAlerts(data);
    startAlertsStream();
  } catch (err) {
    status.textContent = `Notifications unavailable: ${err.message}`;
  } finally {
    alertsState.loading = false;
  }
}

const reminderActions = new Map([
  ["inquiries_overdue", "Review inquiries"],
  ["review_performance", "Review performance"],
  ["retraining_due", "View retraining"]
]);

function openReminder(kind) {
  document.getElementById("closeAlertsBtn").click();
  if (kind === "inquiries_overdue") {
    document.getElementById("unmatchedSearch").value = "";
    document.querySelector('.nav-item[data-target="unmatched"]').click();
    loadUnmatched();
    return;
  }
  document.querySelector('.nav-item[data-target="overview"]').click();
  const target = kind === "retraining_due" ? "retrainQuickBtn" : "analyticsInsight";
  document.getElementById(target)?.scrollIntoView({ block: "center" });
}

// Both the legacy inbox and the activity log supply titles, but no category.
const alertHeadings = new Map([
  ["registered", "New citizen account verified"],
  ["reset password", "Administrator password changed"],
  ["history cleared", "A citizen cleared their chat history"],
  ["link unresolved", "Question linked to an answer"],
  ["dismiss unresolved", "Question dismissed"],
  ["update offices", "Office directory updated"],
  ["trigger training", "Model retraining requested"],
  ["retrain", "Model retraining requested"]
]);

function alertHeading(alert) {
  const title = alert.title?.trim() || "New VISTA notification";
  if (alert.details?.reminder) return title;
  if (alert.status === "needs review" || /^unanswered( question)?$/i.test(title)) {
    return "Unanswered question";
  }
  return alertHeadings.get(title.toLowerCase()) || title;
}

function showNewAlerts(data, added) {
  // An older inbox page doesn't include the new arrival. Never preview an unrelated row.
  const latest = alertsState.offset === 0 && data.alerts[0];
  if (!latest || added > 1) {
    showToast(added === 1 ? "New VISTA notification" : `${added} new VISTA notifications`,
      "Open the first page of Notifications to review the latest updates.");
    return;
  }
  const heading = latest.status === "needs review" ? "New unanswered question" : alertHeading(latest);
  const message = (latest.message || "").replace(/\s+/g, " ").trim();
  const characters = Array.from(message);
  const preview = characters.length > 120 ? characters.slice(0, 119).join("").trimEnd() + "…" : message;
  showToast(heading, preview || "Open Notifications for details.", latest.status === "needs review" ? latest.id : null);
}

function renderAlerts(data) {
    const status = document.getElementById("alertsStatus");
    const count = document.getElementById("alertsUnreadCount");
    alertsState.items = data.alerts;
    if (lastAlertTotal !== null && data.total > lastAlertTotal) {
      showNewAlerts(data, data.total - lastAlertTotal);
      if (document.getElementById("unmatched").classList.contains("active")) loadUnmatched();
    } else if (lastAlertTotal === null && data.unread_count) {
      showToast(`You have ${data.unread_count} unread notification${data.unread_count === 1 ? "" : "s"}.`);
    }
    lastAlertTotal = data.total;
    count.textContent = data.unread_count;
    count.hidden = data.unread_count === 0;
    document.getElementById("alertsBellBtn").setAttribute("aria-label", `Notifications: ${data.unread_count} unread`);
    status.textContent = data.total ? `${data.unread_count} unread of ${data.total} notifications` : "No notifications yet.";
    document.getElementById("alertsPrevBtn").disabled = alertsState.offset === 0;
    document.getElementById("alertsNextBtn").disabled = alertsState.offset + 50 >= data.total;
    const list = document.getElementById("alertsList");
    const expanded = new Set(Array.from(list.querySelectorAll("details[open]"), el => el.dataset.id));
    list.innerHTML = data.alerts.map(alert => `
      <article class="alert-item ${alert.is_read ? "" : "unread"}">
        <div class="alert-heading"><h3>${escapeHtml(alertHeading(alert))}</h3><span class="alert-status ${escapeHtml(alert.status)}">${escapeHtml(alert.status)}</span></div>
        <p>${escapeHtml(alert.message)}</p>
        <time datetime="${escapeHtml(alert.updated_at)}">${escapeHtml(new Date(alert.updated_at).toLocaleString())}</time>
        ${Object.keys(alert.details).length ? `<details data-id="${escapeHtml(String(alert.id))}" ${expanded.has(String(alert.id)) ? "open" : ""}><summary>View details</summary>${formatAlertDetails(alert.details)}</details>` : ""}
        ${alert.status === "needs review" ? `<button type="button" class="btn secondary small alert-question-btn" data-id="${escapeHtml(String(alert.id))}">View question</button>` : ""}
        ${reminderActions.has(alert.details.reminder) ? `<button type="button" class="btn primary small alert-reminder-btn" data-reminder="${alert.details.reminder}" data-id="${escapeHtml(String(alert.id))}" data-read="true">${reminderActions.get(alert.details.reminder)}</button>` : ""}
        <button type="button" class="btn secondary small alert-read-btn" data-id="${escapeHtml(String(alert.id))}" data-read="${!alert.is_read}">Mark as ${alert.is_read ? "unread" : "read"}</button>
      </article>
    `).join("");
}

async function openAlertQuestion(item) {
  document.getElementById("closeAlertsBtn").click();
  document.getElementById("unmatchedSearch").value = "";
  document.querySelector('.nav-item[data-target="unmatched"]').click();
  await loadUnmatched();
  const match = Array.from(document.querySelectorAll("#unmatched-tbody .link-btn")).find(btn =>
    item.details.query_id != null
      ? btn.getAttribute("data-question_id") === String(item.details.query_id)
      : btn.dataset.question === item.message
  );
  if (match) match.focus();
  else showToast("This question is no longer in the unmatched list.");
}

async function startAlertsStream() {
  const token = sessionStorage.getItem("vista_admin_token");
  if (!token || !adminState.authenticated) return;
  const offset = alertsState.offset;
  if (streamController && streamOffset === offset && streamToken === token) return;
  streamController?.abort();
  const controller = new AbortController();
  streamController = controller;
  streamOffset = offset;
  streamToken = token;
  try {
    const res = await adminFetch(`${API_URL}/api/admin/alerts/stream?offset=${offset}`, {
      signal: controller.signal, cache: "no-store", headers: { Accept: "text/event-stream" }
    });
    if (!res.ok) throw new Error("Live notifications unavailable.");
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let pending = "";
    while (!controller.signal.aborted && adminState.authenticated && token === sessionStorage.getItem("vista_admin_token")) {
      const { value, done } = await reader.read();
      if (done) break;
      if (controller.signal.aborted || !adminState.authenticated || token !== sessionStorage.getItem("vista_admin_token")) break;
      pending += value;
      let boundary;
      while ((boundary = pending.indexOf("\n\n")) !== -1) {
        const event = pending.slice(0, boundary);
        pending = pending.slice(boundary + 2);
        if (event.startsWith("data: ") && alertsState.offset === offset) renderAlerts(JSON.parse(event.slice(6)));
      }
    }
  } catch (error) {
    if (!controller.signal.aborted) document.getElementById("alertsStatus").textContent = "Reconnecting to live notifications…";
  } finally {
    controller.abort();
    if (streamController === controller) streamController = null;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const alerts = document.getElementById("adminAlerts");
  const bell = document.getElementById("alertsBellBtn");
  const panel = document.getElementById("alertsPanel");
  document.getElementById("toastQuestion").addEventListener("click", event => {
    const id = event.currentTarget.dataset.id;
    hideToast();
    if (!adminState.authenticated) return;
    // Use the inbox action so navigation and read status stay consistent.
    const button = Array.from(document.querySelectorAll("#alertsList .alert-question-btn"))
      .find(item => item.dataset.id === id);
    if (button) button.click();
    else showToast("Open Notifications to find this question on the first page.");
  });
  // The desktop topbar is hidden on small screens.
  const media = window.matchMedia("(max-width: 900px)");
  const placeBell = () => {
    const parent = document.querySelector(media.matches ? ".mobile-topbar" : ".topbar-right");
    parent.prepend(alerts);
  };
  placeBell();
  media.addEventListener("change", placeBell);
  bell.addEventListener("click", () => {
    if (!adminState.authenticated) return;
    panel.hidden = !panel.hidden;
    bell.setAttribute("aria-expanded", String(!panel.hidden));
    if (!panel.hidden) loadAlerts();
  });
  document.getElementById("closeAlertsBtn").addEventListener("click", () => {
    panel.hidden = true;
    bell.setAttribute("aria-expanded", "false");
    bell.focus();
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !panel.hidden) document.getElementById("closeAlertsBtn").click();
  });
  document.addEventListener("click", event => {
    if (!alerts.contains(event.target)) {
      panel.hidden = true;
      bell.setAttribute("aria-expanded", "false");
    }
  });
  document.getElementById("alertsList").addEventListener("click", async event => {
    const button = event.target.closest(".alert-read-btn, .alert-question-btn, .alert-reminder-btn");
    if (!button || alertsState.updating) return;
    if (button.dataset.reminder) {
      openReminder(button.dataset.reminder);
      if (!button.closest(".unread")) return;
    }
    const question = button.classList.contains("alert-question-btn")
      ? alertsState.items.find(item => String(item.id) === button.dataset.id) : null;
    if (question) {
      openAlertQuestion(question);
      if (question.is_read) return;
    }
    alertsState.updating = true;
    button.disabled = true;
    try {
      const res = await adminFetch(`${API_URL}/api/admin/alerts/${button.dataset.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_read: Boolean(question) || button.dataset.read === "true" })
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Unable to update notification.");
    } catch (err) {
      console.error("Failed to update admin notification", err);
      showToast(`Failed to update notification: ${err.message}`);
    } finally {
      alertsState.updating = false;
      button.disabled = false;
      loadAlerts();
    }
  });
  for (const [id, direction] of [["alertsPrevBtn", -1], ["alertsNextBtn", 1]]) {
    document.getElementById(id).addEventListener("click", () => {
      if (alertsState.loading || alertsState.updating) return;
      alertsState.offset = Math.max(0, alertsState.offset + direction * 50);
      loadAlerts();
    });
  }
  loadAlerts();
  setInterval(() => { if (!adminState.authenticated || !streamController) loadAlerts(); }, 5000);
});
