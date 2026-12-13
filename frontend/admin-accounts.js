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
  async function loadAudit() {
    const version = ++generation;
    const token = sessionStorage.getItem("vista_admin_token");
    const query = new URLSearchParams(new FormData(filters));
    query.set("page", page);
    const body = byId("auditRows");
    body.replaceChildren();
    byId("auditStatus").textContent = "Loading activity…";
    byId("auditPrev").disabled = byId("auditNext").disabled = true;
    try {
      const res = await adminFetch(`${API_URL}/api/admin/activity?${query}`);
      if (!res.ok) throw new Error("Unable to load activity.");
      const data = await res.json();
      if (version !== generation || !adminState.authenticated || token !== sessionStorage.getItem("vista_admin_token")) return;
      for (const item of data.items) {
        const row = body.insertRow();
        for (const value of [new Date(item.created_at).toLocaleString(), item.actor, item.role, item.module, item.action, item.description, item.status])
          row.insertCell().textContent = value;
      }
      byId("auditStatus").textContent = data.total ? `Page ${page+1} of ${Math.ceil(data.total/50)} · ${data.total} activities` : "No matching activity.";
      byId("auditPrev").disabled = page === 0;
      byId("auditNext").disabled = (page+1)*50 >= data.total;
    } catch (error) {
      if (version === generation) byId("auditStatus").textContent = error.message;
    }
  }
  document.querySelector('[data-target="audit"]').onclick = () => { page=0; loadAudit(); };
  filters.onsubmit = event => { event.preventDefault(); page=0; loadAudit(); };
  byId("auditPrev").onclick = () => { page--; loadAudit(); };
  byId("auditNext").onclick = () => { page++; loadAudit(); };
})();
