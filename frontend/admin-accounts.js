(() => {
  const byId = id => document.getElementById(id);
  const dialog = byId("recoveryDialog");
  const requestForm = byId("recoveryRequest");
  const resetForm = byId("recoveryReset");
  function showReset(ready) {
    requestForm.hidden = ready;
    resetForm.hidden = !ready;
    byId("recoveryHaveCode").textContent = ready ? "Request another code" : "I already have a code";
  }
  byId("forgotAdminPassword").onclick = () => {
    showReset(false);
    byId("recoveryHaveCode").hidden = false;
    byId("recoveryStatus").textContent = "";
    dialog.showModal();
  };
  byId("recoveryClose").onclick = () => dialog.close();
  byId("recoveryHaveCode").onclick = () => showReset(resetForm.hidden);
  dialog.addEventListener("close", () => { requestForm.reset(); resetForm.reset(); });
  for (const [form, path] of [[requestForm,"forgot-password"],[resetForm,"reset-password"]]) {
    form.onsubmit = async event => {
      event.preventDefault();
      const button = form.querySelector("button");
      button.disabled = true;
      try {
        const res = await fetch(`${API_URL}/api/accounts/${path}`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify(Object.fromEntries(new FormData(form)))
        });
        const data = await res.json().catch(() => ({ detail: "Email service unavailable. Please try again later." }));
        if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Check your entries and try again.");
        byId("recoveryStatus").textContent = data.message;
        if (form === requestForm) { showReset(true); resetForm.elements.code.focus(); }
        else {
          resetForm.reset();
          resetForm.hidden = true;
          byId("recoveryHaveCode").hidden = true;
          byId("recoveryClose").focus();
        }
      } catch (error) {
        byId("recoveryStatus").textContent = error.message;
      } finally { button.disabled = false; }
    };
  }
  let page = 0;
  let generation = 0;
  const filters = byId("auditFilters");
  const body = byId("auditRows");
  const headers = Array.from(body.closest("table").tHead.rows[0].cells, cell => cell.textContent);
  const pageSize = 50;
  let appliedFilters = new URLSearchParams();
  function displayLabel(value) {
    return String(value || "—").replaceAll("_", " ").replace(/^./, char => char.toUpperCase());
  }
  function addActivity(item) {
    const row = body.insertRow();
    const cells = headers.map(label => {
      const cell = row.insertCell();
      cell.dataset.label = label;
      return cell;
    });
    const date = new Date(item.created_at);
    const time = document.createElement("span");
    time.className = "audit-time";
    time.textContent = date.toLocaleTimeString();
    cells[0].append(date.toLocaleDateString(), time);
    cells[1].textContent = item.actor || "—";
    cells[2].textContent = /^admin(istrator)?$/i.test(item.role) ? "Administrator" : displayLabel(item.role);
    cells[3].textContent = displayLabel(item.module);
    cells[4].textContent = displayLabel(item.action);
    cells[5].textContent = item.description || "—";
    const badge = document.createElement("span");
    badge.className = "audit-status";
    badge.dataset.status = (item.status || "").toLowerCase();
    badge.textContent = displayLabel(item.status);
    cells[6].append(badge);
  }
  async function loadAudit() {
    const version = ++generation;
    const token = sessionStorage.getItem("vista_admin_token");
    const query = new URLSearchParams(appliedFilters);
    query.set("page", page);
    body.replaceChildren();
    byId("auditPage").textContent = "";
    byId("auditStatus").textContent = "Loading activity…";
    byId("auditPrev").disabled = byId("auditNext").disabled = true;
    try {
      const res = await adminFetch(`${API_URL}/api/admin/activity?${query}`);
      if (!res.ok) throw new Error("Unable to load activity.");
      const data = await res.json();
      if (version !== generation || !adminState.authenticated || token !== sessionStorage.getItem("vista_admin_token")) return;
      data.items.forEach(addActivity);
      body.closest(".audit-results").scrollTop = 0;
      const start = page * pageSize;
      byId("auditStatus").textContent = data.total
        ? `${start + 1}–${start + data.items.length} of ${data.total} ${data.total === 1 ? "activity" : "activities"}`
        : "No matching activity.";
      byId("auditPage").textContent = data.total ? `Page ${page + 1} of ${Math.ceil(data.total / pageSize)}` : "";
      byId("auditPrev").disabled = page === 0;
      byId("auditNext").disabled = start + pageSize >= data.total;
    } catch (error) {
      if (version === generation) byId("auditStatus").textContent = error.message;
    }
  }
  function applyFilters() {
    appliedFilters = new URLSearchParams(new FormData(filters));
    page = 0;
    loadAudit();
  }
  document.querySelector('[data-target="audit"]').onclick = applyFilters;
  filters.onsubmit = event => { event.preventDefault(); applyFilters(); };
  filters.querySelectorAll("select").forEach(select => select.onchange = applyFilters);
  byId("auditReset").onclick = () => {
    filters.reset();
    applyFilters();
  };
  byId("auditPrev").onclick = () => { page--; loadAudit(); };
  byId("auditNext").onclick = () => { page++; loadAudit(); };
})();
