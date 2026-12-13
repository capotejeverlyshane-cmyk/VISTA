const adminNotifications = (() => {
  const bell = document.getElementById("notificationBell");
  const badge = document.getElementById("notificationBadge");
  const inbox = document.getElementById("notificationInbox");
  const list = document.getElementById("notificationList");
  const status = document.getElementById("notificationStatus");
  const newer = document.getElementById("notificationNewer");
  const older = document.getElementById("notificationOlder");
  const mobile = window.matchMedia("(max-width: 900px)");
  let controller;
  let retryTimer;
  let page = 0;
  let lastTotal = null;

  function positionBell() {
    const next = document.getElementById(mobile.matches ? "mobileThemeBtn" : "serverStatus");
    next.before(bell);
  }
  positionBell();
  mobile.addEventListener("change", positionBell);

  async function changeReadState(item, read) {
    const response = await adminFetch(`${API_URL}/api/admin/notifications/${item.query_id}`, {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_read: read })
    });
    if (!response.ok) throw new Error("Unable to update notification.");
  }

  async function openQuestion(item) {
    if (!item.is_read) await changeReadState(item, true);
    inbox.hidePopover();
    document.querySelector('.nav-item[data-target="unmatched"]').click();
    document.getElementById("unmatchedSearch").value = "";
    await loadUnmatched();
    const button = document.querySelector(`#unmatched-tbody .link-btn[data-question_id="${item.query_id}"]`);
    if (button) button.focus();
    else showToast("This question is no longer in the displayed review queue.");
  }

  function action(label, run) {
    const button = document.createElement("button");
    button.className = "btn secondary small";
    button.textContent = label;
    button.onclick = async () => {
      button.disabled = true;
      try {
        await run();
      } catch {
        status.textContent = "Could not update the notification. Try again.";
      } finally {
        button.disabled = false;
      }
    };
    return button;
  }

  function render(snapshot) {
    const { items, total, unread } = snapshot;
    const newCount = lastTotal === null ? 0 : total - lastTotal;
    if (newCount > 0) {
      showToast(newCount === 1 ? "A new unanswered question needs review." :
        `${newCount} new unanswered questions need review.`);
      if (document.getElementById("unmatched").classList.contains("active")) {
        loadUnmatched().then(() => filterUnmatched());
      }
    } else if (lastTotal === null && unread > 0) {
      showToast(`You have ${unread} unread notification${unread === 1 ? "" : "s"}.`);
    }
    lastTotal = total;
    badge.hidden = unread === 0;
    badge.textContent = unread > 99 ? "99+" : String(unread);
    bell.setAttribute("aria-label", `Notifications, ${unread} unread`);
    status.textContent = total ? `${unread} unread` : "No unanswered-question notifications yet.";
    newer.hidden = page === 0;
    older.hidden = (page + 1) * 20 >= total;
    list.replaceChildren(...items.map(item => {
      const row = document.createElement("li");
      const title = document.createElement("strong");
      title.textContent = item.is_read ? "Unanswered question" : "Unread · Unanswered question";
      const question = document.createElement("p");
      question.textContent = item.question;
      const date = document.createElement("time");
      date.dateTime = item.created_at;
      date.textContent = new Date(item.created_at).toLocaleString();
      row.append(title, question, date, action("View question", () => openQuestion(item)),
        action(item.is_read ? "Mark unread" : "Mark read", () => changeReadState(item, !item.is_read)));
      return row;
    }));
  }

  async function connect() {
    clearTimeout(retryTimer);
    controller?.abort();
    controller = new AbortController();
    const { signal } = controller;
    try {
      const response = await adminFetch(`${API_URL}/api/admin/notifications/stream?page=${page}`,
        { signal, cache: "no-store", headers: { Accept: "text/event-stream" } });
      if (!response.ok) throw new Error("Stream unavailable");
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "";
      while (!signal.aborted) {
        const { value, done } = await reader.read();
        if (done || signal.aborted) break;
        buffer += value;
        let boundary;
        while ((boundary = buffer.indexOf("\n\n")) !== -1) {
          const event = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          if (event.startsWith("data: ")) render(JSON.parse(event.slice(6)));
        }
      }
    } catch (error) {
      if (signal.aborted) return;
    }
    if (!signal.aborted) {
      status.textContent = "Live notifications disconnected. Reconnecting…";
      retryTimer = setTimeout(connect, 3000);
    }
  }

  function goToPage(next) {
    page = next;
    list.replaceChildren();
    newer.hidden = older.hidden = true;
    status.textContent = "Loading notifications…";
    connect();
  }
  newer.onclick = () => goToPage(page - 1);
  older.onclick = () => goToPage(page + 1);

  function stop() {
    clearTimeout(retryTimer);
    controller?.abort();
    inbox.hidePopover();
    lastTotal = null;
    badge.hidden = true;
    bell.setAttribute("aria-label", "Notifications");
    list.replaceChildren();
  }
  return { start: () => goToPage(0), stop };
})();
