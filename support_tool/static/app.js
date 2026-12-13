const searchForm = document.getElementById("search-form");
const searchInput = document.getElementById("search-input");
const searchResults = document.getElementById("search-results");
const ticketsView = document.getElementById("tickets-view");
const flagsView = document.getElementById("flags-view");
const flagFilter = document.getElementById("flag-filter");
const ticketFiltersBox = document.getElementById("ticket-filters");
const toastEl = document.getElementById("toast");

let allTickets = [];
let flagsData = null;

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showToast(msg) {
  toastEl.textContent = msg;
  toastEl.classList.remove("hidden");
  setTimeout(() => toastEl.classList.add("hidden"), 2800);
}

function statusBadge(status) {
  return `<span class="badge badge-${esc(status)}">${esc(status.toUpperCase())}</span>`;
}

async function runSearch(query) {
  const q = (query || "").trim();
  if (!q) return;
  searchInput.value = q;
  const res = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
  const data = await res.json();

  if (!data.orders || data.orders.length === 0) {
    searchResults.innerHTML = `<p class="empty-state">No orders found for <strong>${esc(q)}</strong>.</p>`;
    return;
  }

  const flagBadges = [];
  if (data.flags.includes("delayed_shipment_gt_7d")) {
    flagBadges.push(`<span class="badge badge-flag">Shipped &gt; 7d</span>`);
  }
  if (data.flags.includes("multiple_open_tickets")) {
    flagBadges.push(`<span class="badge badge-flag">${data.open_ticket_count} Open Tickets</span>`);
  }

  const headerHtml = `
    <div class="customer-banner">
      <div>
        <strong>${esc(data.customer_name)}</strong>
        <div class="meta">Phone: ${esc(data.matched_phone)} &bull; ${data.orders.length} order(s), newest first</div>
      </div>
      <div>${flagBadges.join(" ")}</div>
    </div>
  `;

  const ordersHtml = data.orders
    .map((o) => {
      const classes = ["order-card"];
      if (o.is_direct_match) classes.push("direct-match");
      if (o.is_delayed) classes.push("delayed");
      const tracking = o.courier
        ? `${esc(o.courier)} &bull; AWB: <code>${esc(o.awb)}</code>`
        : "Courier not assigned yet";
      return `
        <div class="${classes.join(" ")}">
          <div class="row-top">
            <div>
              <strong>${esc(o.order_id)}</strong>
              ${o.is_direct_match ? '<span class="badge badge-channel">Matched</span>' : ""}
              ${o.is_delayed ? '<span class="badge badge-flag">Delayed &gt; 7d</span>' : ""}
            </div>
            ${statusBadge(o.status)}
          </div>
          <div class="meta">${esc(o.items)} &bull; ₹${esc(o.total)} &bull; Pin ${esc(o.pincode)}</div>
          <div class="meta">${esc(o.created_at)} (${o.days_since_order}d ago) &bull; ${tracking}</div>
        </div>
      `;
    })
    .join("");

  searchResults.innerHTML = headerHtml + ordersHtml;
}

function renderTickets() {
  const mode = flagFilter.value;
  const filtered = allTickets.filter((t) => {
    if (mode === "flagged") return t.flag_delayed_shipment || t.flag_multiple_open_tickets;
    if (mode === "delayed") return t.flag_delayed_shipment;
    if (mode === "multi") return t.flag_multiple_open_tickets;
    return true;
  });

  if (filtered.length === 0) {
    ticketsView.innerHTML = `<p class="empty-state">No open tickets match this filter.</p>`;
    return;
  }

  ticketsView.innerHTML = filtered
    .map((t) => {
      const flags = [];
      if (t.flag_delayed_shipment) {
        flags.push(`<span class="badge badge-flag">Shipped &gt; 7d (${esc(t.delayed_order_ids.join(", "))})</span>`);
      }
      if (t.flag_multiple_open_tickets) {
        flags.push(`<span class="badge badge-flag">${t.open_ticket_count} Open Tickets</span>`);
      }

      const o = t.latest_order;
      const latestHtml = o
        ? `
          <div class="latest-order-box">
            <div class="row-top">
              <span>Latest order: <strong>${esc(o.order_id)}</strong> (${esc(o.items)})</span>
              ${statusBadge(o.status)}
            </div>
            <div class="meta">
              ${esc(o.created_at)} (${o.days_since_order}d ago) &bull;
              ${o.courier ? `${esc(o.courier)} (${esc(o.awb)})` : "Pending dispatch"}
            </div>
          </div>
        `
        : `<div class="latest-order-box">No orders found for phone ${esc(t.customer_phone)}.</div>`;

      return `
        <article class="ticket-card" data-ticket-id="${esc(t.ticket_id)}">
          <div class="row-top">
            <div>
              <strong>${esc(t.ticket_id)}</strong> &bull; ${esc(t.customer_name)} (${esc(t.customer_phone)})
              <span class="badge badge-channel">${esc(t.channel)}</span>
            </div>
            <div>${flags.join(" ")}</div>
          </div>
          <div class="ticket-msg">"${esc(t.message)}"</div>
          ${latestHtml}
          <label class="meta" for="reply-${esc(t.ticket_id)}">Suggested reply (editable):</label>
          <textarea class="reply-box" id="reply-${esc(t.ticket_id)}">${esc(t.suggested_reply)}</textarea>
          <div class="ticket-actions">
            <div>
              <button type="button" class="btn btn-secondary btn-sm inspect-btn" data-phone="${esc(t.customer_phone)}">
                View All Orders (${t.total_customer_orders})
              </button>
              <button type="button" class="btn btn-secondary btn-sm reset-btn" data-ticket-id="${esc(t.ticket_id)}">
                Reset Draft
              </button>
            </div>
            <button type="button" class="btn btn-primary btn-sm send-btn" data-ticket-id="${esc(t.ticket_id)}">
              Send &amp; Resolve
            </button>
          </div>
        </article>
      `;
    })
    .join("");
}

function renderFlags() {
  if (!flagsData) return;
  const delayedHtml = flagsData.delayed_orders
    .map(
      (o) => `
      <div class="flag-item">
        <div class="row-top">
          <strong>${esc(o.order_id)} &bull; ${esc(o.customer_name)} (${esc(o.customer_phone)})</strong>
          <span class="badge badge-flag">${o.days_since_order} days since shipped</span>
        </div>
        <div class="meta">${esc(o.items)} &bull; ${esc(o.courier)} (${esc(o.awb)})</div>
        <div style="margin-top:6px;">
          <button type="button" class="btn btn-secondary btn-sm inspect-btn" data-phone="${esc(o.customer_phone)}">Inspect Customer</button>
        </div>
      </div>`
    )
    .join("");

  const multiHtml = flagsData.multi_ticket_customers
    .map(
      (c) => `
      <div class="flag-item">
        <div class="row-top">
          <strong>${esc(c.customer_name)} (${esc(c.customer_phone)})</strong>
          <span class="badge badge-flag">${c.open_count} Open Tickets</span>
        </div>
        <div style="margin-top:6px;">
          <button type="button" class="btn btn-secondary btn-sm inspect-btn" data-phone="${esc(c.customer_phone)}">Inspect Customer</button>
        </div>
      </div>`
    )
    .join("");

  flagsView.innerHTML = `
    <h3>Customers with &gt; 1 Open Ticket (${flagsData.multi_ticket_customers.length})</h3>
    ${multiHtml || '<p class="empty-state">None.</p>'}
    <h3>Orders Shipped &gt; 7 Days Ago &amp; Not Delivered (${flagsData.delayed_orders.length})</h3>
    ${delayedHtml || '<p class="empty-state">None.</p>'}
  `;
}

async function refreshAll() {
  const [tRes, fRes] = await Promise.all([fetch("/api/tickets"), fetch("/api/flags")]);
  const tJson = await tRes.json();
  flagsData = await fRes.json();
  allTickets = tJson.tickets || [];

  document.getElementById("stat-orders").textContent = flagsData.stats.total_orders;
  document.getElementById("stat-tickets").textContent = flagsData.stats.open_tickets;
  document.getElementById("stat-delayed").textContent = flagsData.stats.delayed_shipments;
  document.getElementById("stat-multi").textContent = flagsData.stats.multi_ticket_customers;

  renderTickets();
  renderFlags();
}

searchForm.addEventListener("submit", (e) => {
  e.preventDefault();
  runSearch(searchInput.value);
});

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => runSearch(chip.dataset.query));
});

flagFilter.addEventListener("change", renderTickets);

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");
    const isTickets = tab.dataset.tab === "tickets";
    ticketsView.classList.toggle("hidden", !isTickets);
    ticketFiltersBox.classList.toggle("hidden", !isTickets);
    flagsView.classList.toggle("hidden", isTickets);
  });
});

document.addEventListener("click", async (e) => {
  const inspectBtn = e.target.closest(".inspect-btn");
  if (inspectBtn) {
    runSearch(inspectBtn.dataset.phone);
    return;
  }

  const resetBtn = e.target.closest(".reset-btn");
  if (resetBtn) {
    const tid = resetBtn.dataset.ticketId;
    const t = allTickets.find((item) => item.ticket_id === tid);
    if (t) document.getElementById(`reply-${tid}`).value = t.suggested_reply;
    return;
  }

  const sendBtn = e.target.closest(".send-btn");
  if (sendBtn) {
    const tid = sendBtn.dataset.ticketId;
    const replyText = document.getElementById(`reply-${tid}`).value.trim();
    if (!replyText) {
      showToast("Reply cannot be empty.");
      return;
    }
    sendBtn.disabled = true;
    const res = await fetch(`/api/tickets/${encodeURIComponent(tid)}/resolve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reply_text: replyText }),
    });
    if (res.ok) {
      showToast(`Sent reply and resolved ${tid}`);
      await refreshAll();
    } else {
      const err = await res.json();
      showToast(err.error || "Failed to resolve ticket.");
      sendBtn.disabled = false;
    }
  }
});

refreshAll();
runSearch("9876500011");
