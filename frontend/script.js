// GymBase staff UI. Plain JS: every view calls the Flask API with fetch()
// and renders the JSON it gets back. No SQL lives in the browser.

// ---------- shared helpers ----------
async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.error || `Request failed (${res.status})`);
    err.detail = data.detail;
    throw err;
  }
  return data;
}

function esc(value) {
  if (value === null || value === undefined) return "";
  return String(value).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function money(v) {
  if (v === null || v === undefined || v === "") return "";
  return "$" + Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function toast(message, kind = "ok") {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.className = `show ${kind}`;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (el.className = ""), 3200);
}

// columns: [{ key, label, num?, format?(value,row) -> html }]
// actions: [{ label, kind?, onClick(row) }]
function renderTable(container, columns, rows, actions = []) {
  if (!rows.length) {
    container.innerHTML = `<div class="empty">No matching records.</div>`;
    return;
  }
  const head = columns.map((c) => `<th class="${c.num ? "num" : ""}">${esc(c.label)}</th>`).join("")
    + (actions.length ? "<th></th>" : "");
  const body = rows.map((row, i) => {
    const cells = columns.map((c) => {
      const html = c.format ? c.format(row[c.key], row) : esc(row[c.key]);
      return `<td class="${c.num ? "num" : ""}">${html}</td>`;
    }).join("");
    const btns = actions.map((a, j) =>
      `<button class="small ${a.kind || "secondary"}" data-row="${i}" data-act="${j}">${esc(a.label)}</button>`).join("");
    return `<tr>${cells}${actions.length ? `<td class="actions">${btns}</td>` : ""}</tr>`;
  }).join("");
  container.innerHTML = `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
  container.querySelectorAll("button[data-act]").forEach((b) => {
    b.addEventListener("click", () => actions[b.dataset.act].onClick(rows[b.dataset.row]));
  });
}

// fields: [{ name, label, type?: "text"|"number"|"date"|"datetime-local"|"email"|"select",
//            options?: [{value,label}], value?, required?, step? }]
function openForm(title, fields, onSubmit, onChange) {
  const modal = document.getElementById("modal");
  document.getElementById("modal-title").textContent = title;
  document.getElementById("modal-error").textContent = "";
  document.getElementById("modal-fields").innerHTML = fields.map((f) => {
    const req = f.required === false ? "" : "required";
    const val = f.value ?? "";
    let input;
    if (f.type === "select") {
      const opts = f.options.map((o) =>
        `<option value="${esc(o.value)}" ${String(o.value) === String(val) ? "selected" : ""}>${esc(o.label)}</option>`).join("");
      input = `<select name="${f.name}" ${req}><option value="">Choose…</option>${opts}</select>`;
    } else {
      input = `<input name="${f.name}" type="${f.type || "text"}" value="${esc(val)}" ${req}
               ${f.step ? `step="${f.step}"` : ""} ${f.readonly ? "readonly" : ""}>`;
    }
    return `<div class="field"><label>${esc(f.label)}</label>${input}</div>`;
  }).join("");

  const form = document.getElementById("modal-form");
  form.onsubmit = async (e) => {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(form).entries());
    try {
      await onSubmit(values);
      modal.close();
    } catch (err) {
      document.getElementById("modal-error").textContent =
        err.message + (err.detail ? ` (${err.detail})` : "");
    }
  };
  form.onchange = onChange ? (e) => onChange(e.target, form) : null;
  document.getElementById("modal-cancel").onclick = () => modal.close();
  modal.showModal();
}

function sqlBlock(sql) {
  return sql ? `<details class="sql"><summary>Show SQL</summary><pre>${esc(sql)}</pre></details>` : "";
}

// ---------- lookups for dropdowns (refreshed after every change) ----------
let L = null;
async function loadLookups() { L = await api("/api/lookups"); return L; }

const fullName = (r) => `${r.Fname} ${r.Lname}`;
const opts = {
  plans: () => L.plans.map((p) => ({ value: p.P_ID, label: `${p.Name} (${money(p.Monthly_Fee)}/mo)` })),
  styles: () => L.styles.map((s) => ({ value: s.S_ID, label: s.Name })),
  trainers: () => L.trainers.map((t) => ({ value: t.T_ID, label: fullName(t) })),
  members: () => L.members.map((m) => ({ value: m.M_ID, label: `${fullName(m)} (#${m.M_ID})` })),
  memberships: () => L.memberships.map((ms) => ({
    value: ms.MS_ID,
    label: `${fullName(ms)} · ${ms.Plan} · ${money(ms.Locked_Fee)}/mo (#${ms.MS_ID}${ms.End_Date ? ", ends " + ms.End_Date : ""})`,
  })),
};
const selectHtml = (id, options, blank) =>
  `<select id="${id}"><option value="">${blank}</option>${options.map((o) =>
    `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join("")}</select>`;
const badge = (text, kind) => `<span class="badge ${kind}">${esc(text)}</span>`;
const val = (id) => document.getElementById(id).value;
const qs = (params) => new URLSearchParams(params).toString();

async function afterChange(message, rerender) {
  toast(message);
  await loadLookups();
  await rerender();
}

async function confirmDelete(what, path, rerender) {
  if (!confirm(`Delete ${what}? This can't be undone.`)) return;
  try {
    await api(path, { method: "DELETE" });
    await afterChange(`Deleted ${what}.`, rerender);
  } catch (err) {
    toast(err.message, "bad");
  }
}

const views = {};

// ======================= Members + Memberships =======================
views.members = async (main) => {
  main.innerHTML = `
    <h1>Members</h1>
    <p class="subtitle">Look up members, update their details and manage memberships.</p>
    <section class="panel">
      <div class="panel-head"><h2>Members <span class="count" id="m-count"></span></h2>
        <button id="m-add">Add member</button></div>
      <div class="filters">
        <div><label>Search name, email or phone</label><input id="m-q" placeholder="e.g. Duke or 555-0112"></div>
        <button id="m-go" class="secondary">Search</button>
      </div>
      <div id="m-table"></div><div id="m-sql"></div>
    </section>
    <section class="panel">
      <div class="panel-head"><h2>Memberships <span class="count" id="ms-count"></span></h2>
        <button id="ms-add">Add membership</button></div>
      <div class="filters">
        <div><label>Plan</label>${selectHtml("ms-plan", opts.plans(), "All plans")}</div>
        <div><label>Status</label><select id="ms-status"><option value="">Any</option>
          <option>Active</option><option>Ended</option><option>Upcoming</option></select></div>
        <button id="ms-go" class="secondary">Filter</button>
      </div>
      <div id="ms-table"></div><div id="ms-sql"></div>
    </section>`;

  const memberForm = (title, row = {}) => openForm(title, [
    { name: "Fname", label: "First name", value: row.Fname },
    { name: "Lname", label: "Last name", value: row.Lname },
    { name: "Phone", label: "Phone (206-555-0123)", value: row.Phone },
    { name: "Email", label: "Email", value: row.Email },
  ], async (v) => {
    if (row.M_ID) await api(`/api/members/${row.M_ID}`, { method: "PUT", body: v });
    else await api("/api/members", { method: "POST", body: v });
    await afterChange(row.M_ID ? "Member updated." : "Member added.", refresh);
  });

  const membershipForm = (title, row = {}) => openForm(title, [
    row.MS_ID
      ? { name: "M_ID", label: "Member", value: row.M_ID, type: "select", options: opts.members() }
      : { name: "M_ID", label: "Member", type: "select", options: opts.members() },
    { name: "P_ID", label: "Plan", value: row.P_ID, type: "select", options: opts.plans() },
    { name: "Start_Date", label: "Start date", type: "date", value: row.Start_Date || L.today },
    { name: "End_Date", label: "End date (blank = month-to-month)", type: "date", value: row.End_Date, required: false },
    { name: "Locked_Fee", label: "Locked monthly fee (blank = plan's current fee)", type: "number",
      step: "0.01", value: row.Locked_Fee, required: false },
  ], async (v) => {
    if (row.MS_ID) await api(`/api/memberships/${row.MS_ID}`, { method: "PUT", body: v });
    else await api("/api/memberships", { method: "POST", body: v });
    await afterChange(row.MS_ID ? "Membership updated." : "Membership added.", refresh);
  });

  async function loadMembers() {
    const data = await api("/api/members?" + qs({ q: val("m-q") }));
    document.getElementById("m-count").textContent = `(${data.rows.length})`;
    renderTable(document.getElementById("m-table"), [
      { key: "M_ID", label: "ID", num: true },
      { key: "Fname", label: "Name", format: (_, r) => esc(fullName(r)) },
      { key: "Phone", label: "Phone" },
      { key: "Email", label: "Email" },
      { key: "Current_Plan", label: "Current plan", format: (v) => v ? esc(v) : badge("None", "warn") },
    ], data.rows, [
      { label: "Edit", onClick: (r) => memberForm(`Edit member #${r.M_ID}`, r) },
      { label: "Delete", kind: "danger", onClick: (r) => confirmDelete(`member #${r.M_ID} (${fullName(r)})`, `/api/members/${r.M_ID}`, refresh) },
    ]);
    document.getElementById("m-sql").innerHTML = sqlBlock(data.sql);
  }

  async function loadMemberships() {
    const data = await api("/api/memberships?" + qs({ plan: val("ms-plan"), status: val("ms-status") }));
    document.getElementById("ms-count").textContent = `(${data.rows.length})`;
    renderTable(document.getElementById("ms-table"), [
      { key: "MS_ID", label: "ID", num: true },
      { key: "Fname", label: "Member", format: (_, r) => esc(fullName(r)) },
      { key: "Plan", label: "Plan" },
      { key: "Locked_Fee", label: "Locked fee", num: true, format: (v, r) =>
          money(v) + (v < r.List_Fee ? ` <span class="count">(list ${money(r.List_Fee)})</span>` : "") },
      { key: "Start_Date", label: "Start" },
      { key: "End_Date", label: "End", format: (v) => v ? esc(v) : `<span class="count">month-to-month</span>` },
      { key: "Status", label: "Status", format: (v) => badge(v, v === "Active" ? "ok" : v === "Ended" ? "bad" : "warn") },
    ], data.rows, [
      { label: "Edit", onClick: (r) => membershipForm(`Edit membership #${r.MS_ID}`, r) },
      { label: "Delete", kind: "danger", onClick: (r) => confirmDelete(`membership #${r.MS_ID}`, `/api/memberships/${r.MS_ID}`, refresh) },
    ]);
    document.getElementById("ms-sql").innerHTML = sqlBlock(data.sql);
  }

  async function refresh() { await Promise.all([loadMembers(), loadMemberships()]); }

  document.getElementById("m-add").onclick = () => memberForm("Add member");
  document.getElementById("ms-add").onclick = () => membershipForm("Add membership");
  document.getElementById("m-go").onclick = loadMembers;
  document.getElementById("m-q").onkeydown = (e) => { if (e.key === "Enter") loadMembers(); };
  document.getElementById("ms-go").onclick = loadMemberships;
  await refresh();
};

// ======================= Sessions + Bookings =======================
views.sessions = async (main) => {
  main.innerHTML = `
    <h1>Sessions &amp; Bookings</h1>
    <p class="subtitle">Schedule classes, see who's booked, and book members in.</p>
    <section class="panel">
      <div class="panel-head"><h2>Sessions <span class="count" id="s-count"></span></h2>
        <button id="s-add">Schedule session</button></div>
      <div class="filters">
        <div><label>Style</label>${selectHtml("s-style", opts.styles(), "All styles")}</div>
        <div><label>From</label><input id="s-from" type="date"></div>
        <div><label>To</label><input id="s-to" type="date"></div>
        <button id="s-go" class="secondary">Filter</button>
      </div>
      <div id="s-table"></div><div id="s-sql"></div>
    </section>
    <section class="panel" id="roster-panel" hidden>
      <div class="panel-head"><h2 id="roster-title"></h2><button id="r-book">Book a member</button></div>
      <div id="r-table"></div><div id="r-sql"></div>
    </section>`;

  let current = null; // session whose roster is open

  const bookForm = (session) => openForm(`Book into session #${session.SESH_ID}`, [
    { name: "M_ID", label: `Member (${session.Style}, ${session.Date} ${session.Start_Time})`, type: "select", options: opts.members() },
  ], async (v) => {
    await api("/api/bookings", { method: "POST", body: { M_ID: v.M_ID, SESH_ID: session.SESH_ID } });
    current = session;
    await afterChange("Member booked.", refresh);
  });

  async function loadSessions() {
    const data = await api("/api/sessions?" + qs({ style: val("s-style"), from: val("s-from"), to: val("s-to") }));
    document.getElementById("s-count").textContent = `(${data.rows.length})`;
    renderTable(document.getElementById("s-table"), [
      { key: "SESH_ID", label: "ID", num: true },
      { key: "Date", label: "Date", format: (v) => esc(v) + (v >= L.today ? " " + badge("Upcoming", "ok") : "") },
      { key: "Start_Time", label: "Time" },
      { key: "Style", label: "Style" },
      { key: "Length", label: "Min", num: true },
      { key: "Trainers", label: "Trainer(s)" },
      { key: "Booked", label: "Booked", num: true, format: (v, r) =>
          `${v} / ${r.Capacity} ` + (r.Spots_Left === 0 ? badge("Full", "bad") : "") },
    ], data.rows, [
      { label: "Roster", onClick: (r) => openRoster(r) },
      { label: "Book", onClick: (r) => bookForm(r) },
      { label: "Delete", kind: "danger", onClick: (r) => confirmDelete(`session #${r.SESH_ID}`, `/api/sessions/${r.SESH_ID}`, refresh) },
    ]);
    document.getElementById("s-sql").innerHTML = sqlBlock(data.sql);
    if (current) current = data.rows.find((r) => r.SESH_ID === current.SESH_ID) || null;
  }

  async function openRoster(session) {
    current = session;
    const panel = document.getElementById("roster-panel");
    panel.hidden = false;
    document.getElementById("roster-title").innerHTML =
      `Roster: session #${session.SESH_ID} · ${esc(session.Style)} · ${esc(session.Date)} ${esc(session.Start_Time)}
       <span class="count">(${session.Booked} / ${session.Capacity})</span>`;
    document.getElementById("r-book").onclick = () => bookForm(session);
    const data = await api(`/api/sessions/${session.SESH_ID}/roster`);
    renderTable(document.getElementById("r-table"), [
      { key: "M_ID", label: "ID", num: true },
      { key: "Fname", label: "Member", format: (_, r) => esc(fullName(r)) },
      { key: "Phone", label: "Phone" },
      { key: "Booking_Date", label: "Booked on" },
    ], data.rows, [
      { label: "Cancel booking", kind: "danger", onClick: (r) =>
          confirmDelete(`${fullName(r)}'s booking`, `/api/bookings/${r.M_ID}/${session.SESH_ID}`, refresh) },
    ]);
    document.getElementById("r-sql").innerHTML = sqlBlock(data.sql);
    panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  async function refresh() {
    await loadSessions();
    if (current) await openRoster(current);
  }

  document.getElementById("s-add").onclick = () => openForm("Schedule session", [
    { name: "S_ID", label: "Style", type: "select", options: opts.styles() },
    { name: "Date", label: "Date", type: "date", value: L.today },
    { name: "Start_Time", label: "Start time", type: "time", value: "18:00" },
    { name: "Length", label: "Length (minutes, 15-180)", type: "number", value: 60 },
    { name: "Capacity", label: "Capacity (1-100)", type: "number", value: 12 },
    { name: "T_ID", label: "Trainer", type: "select", options: opts.trainers() },
    { name: "T_ID_2", label: "Second trainer (optional)", type: "select", options: opts.trainers(), required: false },
  ], async (v) => {
    const res = await api("/api/sessions", { method: "POST", body: v });
    current = null;
    await afterChange(`Session #${res.id} scheduled.`, loadSessions);
  });
  document.getElementById("s-go").onclick = loadSessions;
  await loadSessions();
};

// ======================= Payments =======================
views.payments = async (main) => {
  main.innerHTML = `
    <h1>Payments</h1>
    <p class="subtitle">Record membership payments and look up payment history.</p>
    <section class="panel">
      <div class="panel-head"><h2>Payment history <span class="count" id="p-count"></span></h2>
        <button id="p-add">Record payment</button></div>
      <div class="filters">
        <div><label>Member</label>${selectHtml("p-member", opts.members(), "All members")}</div>
        <div><label>From</label><input id="p-from" type="date"></div>
        <div><label>To</label><input id="p-to" type="date"></div>
        <button id="p-go" class="secondary">Filter</button>
      </div>
      <div id="p-total" class="hint"></div>
      <div id="p-table"></div><div id="p-sql"></div>
    </section>`;

  const fillFee = (target, form) => {
    if (target.name !== "MS_ID") return;
    const ms = L.memberships.find((m) => String(m.MS_ID) === target.value);
    if (ms && !form.Amount.value) form.Amount.value = Number(ms.Locked_Fee).toFixed(2);
  };

  const paymentForm = (title, row = {}) => openForm(title, [
    { name: "MS_ID", label: "Membership", type: "select", options: opts.memberships(), value: row.MS_ID },
    { name: "Date", label: "Date", type: "date", value: row.Date || L.today },
    { name: "Amount", label: "Amount ($)", type: "number", step: "0.01", value: row.Amount },
  ], async (v) => {
    if (row.PAY_ID) await api(`/api/payments/${row.PAY_ID}`, { method: "PUT", body: v });
    else await api("/api/payments", { method: "POST", body: v });
    await afterChange(row.PAY_ID ? "Payment updated." : "Payment recorded.", load);
  }, fillFee);

  async function load() {
    const data = await api("/api/payments?" + qs({ member: val("p-member"), from: val("p-from"), to: val("p-to") }));
    document.getElementById("p-count").textContent = `(${data.rows.length})`;
    const total = data.rows.reduce((sum, r) => sum + Number(r.Amount), 0);
    document.getElementById("p-total").textContent = `Total shown: ${money(total)}`;
    renderTable(document.getElementById("p-table"), [
      { key: "PAY_ID", label: "ID", num: true },
      { key: "Date", label: "Date" },
      { key: "Fname", label: "Member", format: (_, r) => esc(fullName(r)) },
      { key: "Plan", label: "Plan" },
      { key: "MS_ID", label: "Membership", num: true, format: (v) => "#" + esc(v) },
      { key: "Amount", label: "Amount", num: true, format: money },
    ], data.rows, [
      { label: "Edit", onClick: (r) => paymentForm(`Edit payment #${r.PAY_ID}`, r) },
      { label: "Delete", kind: "danger", onClick: (r) => confirmDelete(`payment #${r.PAY_ID}`, `/api/payments/${r.PAY_ID}`, load) },
    ]);
    document.getElementById("p-sql").innerHTML = sqlBlock(data.sql);
  }

  document.getElementById("p-add").onclick = () => paymentForm("Record payment");
  document.getElementById("p-go").onclick = load;
  await load();
};

// ======================= Reports C1-C5 =======================
const int = (v) => (v === null || v === undefined ? "" : Math.round(Number(v)).toString());
const pct = (v) => (v === null || v === undefined ? "–" : `${Number(v).toFixed(1)}%`);

const REPORTS = {
  c1: {
    title: "C1 · Account balances",
    about: "Bills each membership its locked fee once a month from its start date, compares that with what was paid, and shows who owes money.",
    params: () => `<div><label>As of</label><input id="rp-as_of" type="date" value="${L.today}"></div>
      <div><label>Show</label><select id="rp-only_owing"><option value="1">Only non-zero balances</option><option value="0">All memberships</option></select></div>`,
    cols: [
      { key: "Member", label: "Member" },
      { key: "MS_ID", label: "Membership", num: true, format: (v) => "#" + v },
      { key: "Plan", label: "Plan" },
      { key: "Locked_Fee", label: "Fee", num: true, format: money },
      { key: "Cycles", label: "Months billed", num: true },
      { key: "Billed", label: "Billed", num: true, format: money },
      { key: "Paid", label: "Paid", num: true, format: money },
      { key: "Balance", label: "Balance", num: true, format: money },
      { key: "Status", label: "Status", format: (v) => badge(v, v === "Owes" ? "bad" : v === "Credit" ? "warn" : "ok") },
    ],
  },
  c2: {
    title: "C2 · Trainer utilization",
    about: "For each trainer: sessions taught, styles, how many seats their classes filled, full sessions, and co-taught sessions.",
    params: () => `<div><label>From</label><input id="rp-from" type="date"></div>
      <div><label>To</label><input id="rp-to" type="date"></div>`,
    cols: [
      { key: "Trainer", label: "Trainer" },
      { key: "Styles", label: "Styles" },
      { key: "Sessions", label: "Sessions", num: true },
      { key: "Minutes_Taught", label: "Minutes", num: true, format: int },
      { key: "Bookings", label: "Bookings", num: true, format: int },
      { key: "Seats", label: "Seats", num: true, format: int },
      { key: "Fill_Pct", label: "Fill rate", num: true, format: pct },
      { key: "Full_Sessions", label: "Full", num: true, format: int },
      { key: "Co_Taught", label: "Co-taught", num: true, format: int },
    ],
  },
  c3: {
    title: "C3 · Monthly revenue by plan",
    about: "Payments grouped by month and plan, with each plan's share of that month's total (window function).",
    params: () => `<div><label>Year</label><input id="rp-year" type="number" value="${L.today.slice(0, 4)}"></div>`,
    cols: [
      { key: "Month", label: "Month" },
      { key: "Plan", label: "Plan" },
      { key: "Payments", label: "Payments", num: true },
      { key: "Revenue", label: "Revenue", num: true, format: money },
      { key: "Share_Pct", label: "Share of month", num: true, format: pct },
      { key: "Month_Total", label: "Month total", num: true, format: money },
    ],
  },
  c4: {
    title: "C4 · Member engagement",
    about: "Members with an active membership, how often they book classes, their favorite style, and who hasn't come in lately.",
    params: () => `<div><label>As of</label><input id="rp-as_of" type="date" value="${L.today}"></div>
      <div><label>At risk after (days)</label><input id="rp-days" type="number" value="14"></div>`,
    cols: [
      { key: "Member", label: "Member" },
      { key: "Plan", label: "Plan" },
      { key: "Total_Classes", label: "Classes", num: true },
      { key: "Last_30_Days", label: "Last 30 days", num: true, format: int },
      { key: "Last_Class", label: "Last class" },
      { key: "Days_Since", label: "Days since", num: true },
      { key: "Favorite_Style", label: "Favorite style" },
      { key: "Status", label: "Status", format: (v) => badge(v, v === "Engaged" ? "ok" : v === "At risk" ? "warn" : "bad") },
    ],
  },
  c5: {
    title: "C5 · Plan performance",
    about: "For each plan: active members, average locked-in fee vs list price, monthly recurring revenue, revenue to date, and classes per member.",
    params: () => `<div><label>As of</label><input id="rp-as_of" type="date" value="${L.today}"></div>`,
    cols: [
      { key: "Revenue_Rank", label: "Rank", num: true },
      { key: "Plan", label: "Plan" },
      { key: "List_Fee", label: "List fee", num: true, format: money },
      { key: "Avg_Locked_Fee", label: "Avg locked fee", num: true, format: money },
      { key: "Active_Members", label: "Active members", num: true },
      { key: "Monthly_Recurring", label: "Monthly recurring", num: true, format: money },
      { key: "Revenue_To_Date", label: "Revenue to date", num: true, format: money },
      { key: "Classes_Per_Member", label: "Classes / member", num: true },
    ],
  },
};

let currentReport = "c1";
views.reports = async (main) => {
  main.innerHTML = `
    <h1>Reports</h1>
    <p class="subtitle">Five reports that combine data across all nine tables.</p>
    <div class="tabs" id="r-tabs">${Object.entries(REPORTS).map(([k, r]) =>
      `<button data-r="${k}">${esc(r.title.split(" · ")[0])} ${esc(r.title.split(" · ")[1])}</button>`).join("")}</div>
    <section class="panel">
      <div class="panel-head"><h2 id="rp-title"></h2><span class="count" id="rp-count"></span></div>
      <p class="hint" id="rp-about"></p>
      <div class="filters" id="rp-params"></div>
      <div id="rp-table"></div><div id="rp-sql"></div>
    </section>`;

  async function run() {
    const r = REPORTS[currentReport];
    const params = {};
    document.querySelectorAll("#rp-params [id^=rp-]").forEach((el) => {
      params[el.id.slice(3)] = el.value;
    });
    const data = await api(`/api/reports/${currentReport}?` + qs(params));
    document.getElementById("rp-count").textContent = `${data.rows.length} rows`;
    renderTable(document.getElementById("rp-table"), r.cols, data.rows);
    document.getElementById("rp-sql").innerHTML = sqlBlock(data.sql);
  }

  function select(key) {
    currentReport = key;
    const r = REPORTS[key];
    document.querySelectorAll("#r-tabs button").forEach((b) => b.classList.toggle("active", b.dataset.r === key));
    document.getElementById("rp-title").textContent = r.title;
    document.getElementById("rp-about").textContent = r.about;
    document.getElementById("rp-params").innerHTML = r.params() + `<button id="rp-run" class="secondary">Run</button>`;
    document.getElementById("rp-run").onclick = run;
    return run();
  }

  document.querySelectorAll("#r-tabs button").forEach((b) => (b.onclick = () => select(b.dataset.r)));
  await select(currentReport);
};

async function show(name) {
  document.querySelectorAll("#nav button").forEach((b) =>
    b.classList.toggle("active", b.dataset.view === name));
  const main = document.getElementById("view");
  main.innerHTML = "";
  try {
    await views[name](main);
  } catch (err) {
    main.innerHTML = `<div class="panel form-error">${esc(err.message)}</div>`;
  }
}

document.querySelectorAll("#nav button").forEach((b) =>
  b.addEventListener("click", () => show(b.dataset.view)));

loadLookups().then(() => show("members")).catch((err) => {
  document.getElementById("view").innerHTML = `<div class="panel form-error">${esc(err.message)}</div>`;
});

api("/api/health")
  .then((info) => {
    document.getElementById("db-status").textContent =
      `Connected to MySQL · ${info.host} / ${info.database}`;
  })
  .catch(() => {
    document.getElementById("db-status").textContent = "Not connected to the database. Check backend/.env.";
  });
