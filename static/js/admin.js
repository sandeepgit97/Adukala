/* =====================================================================
   ADUKALA AI ADMIN PANEL
   Dashboard, User Management, Subscription Management, Recipe Management,
   Ingredient Management, AI Monitoring, Feedback Management, Reports.
   ===================================================================== */

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtDate = (d) => d ? new Date(d).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "–";
const fmtTime = (d) => d ? new Date(d).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "–";
const ago = (d) => {
  if (!d) return "Never";
  const mins = Math.round((Date.now() - new Date(d).getTime()) / 60000);
  if (mins < 60) return mins <= 1 ? "Just now" : `${mins} min ago`;
  if (mins < 1440) return `${Math.round(mins / 60)} h ago`;
  return fmtDate(d);
};
const rupees = (n) => "₹" + Number(n || 0).toLocaleString("en-IN");
const STATUS_LABEL = { active: "Paying", trial: "Trial", expired: "Expired", blocked: "Blocked" };
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function toast(text) {
  const t = $("toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.hidden = true; }, 3000);
}

const csrf = () => (document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/) || [])[1] || "";

async function api(path, body) {
  const res = await fetch("/api/admin/" + path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() }, body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.error || `Error ${res.status}`), { status: res.status });
  return data;
}

function tiles(el, list) {
  $(el).innerHTML = list.map(([label, value, sub]) =>
    `<div class="tile"><span>${esc(label)}</span><b>${esc(value ?? "–")}</b><small>${esc(sub || "")}</small></div>`).join("");
}

function bars(el, rows, valueKey, fmt = (v) => v) {
  const max = Math.max(1, ...rows.map((r) => r[valueKey]));
  $(el).innerHTML = rows.map((r) => {
    const day = new Date(r.day + "T00:00:00");
    return `<div class="bar" title="${esc(fmt(r[valueKey]))} on ${fmtDate(day)}"><i style="height:${(r[valueKey] / max) * 100}%"></i><span>${day.getDate()}</span></div>`;
  }).join("");
}

/* ---------- Dashboard ---------- */

async function loadDashboard() {
  const d = await api("stats");
  tiles("tiles", [
    ["Total users", d.counts.users, `${d.counts.new7} new this week`],
    ["Paying subscribers", d.counts.paying, `${d.counts.trial} on free trial`],
    ["Revenue this month", rupees(d.money.month), `${rupees(d.money.total)} all time`],
    ["Searches today", d.searches.today, `${d.searches.week} this week`],
    ["AI Chef requests today", d.aiToday, "See AI Monitoring"],
    ["New feedback", d.feedbackNew, "Waiting for a reply"],
    ["Recipes", d.recipes, `${d.ingredients} ingredients`],
    ["Trial ended, not paid", d.counts.expired, "Can be reminded"],
    ["Blocked", d.counts.blocked, "Can't use the app"],
  ]);
  bars("signups", d.signups, "count");
  const topMax = Math.max(1, ...d.topItems.map((t) => t.count));
  $("topItems").innerHTML = d.topItems.length
    ? d.topItems.map((t) => `<div class="hrow"><span class="hname">${esc(t.name)} <small lang="ml">${esc(t.ml)}</small></span>
        <span class="htrack"><i style="width:${(t.count / topMax) * 100}%"></i></span><b>${t.count}</b></div>`).join("")
    : `<p class="muted">No searches yet.</p>`;
  $("fbBadge").hidden = !d.feedbackNew;
  $("fbBadge").textContent = d.feedbackNew;
}

/* ---------- User Management ---------- */

let userFilter = "all";

function userOps(u) {
  return [
    ["extend", "Add 30 days of plan"],
    u.plan_ends_at ? ["cancel", "Cancel plan"] : null,
    ["reset_trial", "Restart free trial"],
    u.status === "trial" ? ["end_trial", "End trial now"] : null,
    u.is_blocked ? ["unblock", "Unblock"] : ["block", "Block"],
    ["delete", "Delete user"],
  ].filter(Boolean);
}

const actionSelect = (u) => `<select class="act" data-id="${u.id}" data-name="${esc(u.username)}" aria-label="Actions for ${esc(u.username)}">
  <option value="">Actions</option>${userOps(u).map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select>`;

const userCell = (u) => `<b>${esc(u.name || u.username)}</b>${u.is_admin ? ` <span class="pill">Admin</span>` : ""}<br><small class="muted">@${esc(u.username)}</small>`;

async function loadUsers() {
  const q = encodeURIComponent($("userSearch").value.trim());
  const { users } = await api(`users?status=${userFilter}&q=${q}`);
  $("usersTable").innerHTML = `<thead><tr><th>User</th><th>Status</th><th>Plan / trial ends</th><th>Joined</th><th>Last login</th><th class="num">Searches</th><th class="num">Paid</th><th></th></tr></thead>
    <tbody>${users.map((u) => `<tr><td>${userCell(u)}</td><td><span class="pill ${u.status}">${STATUS_LABEL[u.status]}</span></td>
      <td>${fmtDate(u.status === "active" ? u.plan_ends_at : u.trial_ends_at)}</td><td>${fmtDate(u.created_at)}</td><td>${ago(u.last_login_at)}</td>
      <td class="num">${u.search_count}</td><td class="num">${rupees(u.paid_total)}</td><td>${actionSelect(u)}</td></tr>`).join("")
      || `<tr><td colspan="8" class="muted">No users found.</td></tr>`}</tbody>`;
  bindActions($("usersTable"), loadUsers);
}

function bindActions(root, reload) {
  root.querySelectorAll("select.act").forEach((sel) => {
    sel.onchange = async () => {
      const op = sel.value;
      if (!op) return;
      const name = sel.dataset.name;
      if (op === "delete" && !confirm(`Delete @${name}? Their account, payments and history will be removed for good.`)) { sel.value = ""; return; }
      if (op === "block" && !confirm(`Block @${name}? They won't be able to use the app.`)) { sel.value = ""; return; }
      try { await api("update", { userId: Number(sel.dataset.id), op }); toast(`Updated @${name}.`); } catch (err) { toast(err.message); }
      reload();
    };
  });
}

/* ---------- Subscription Management ---------- */

async function loadSubs() {
  const d = await api("subscriptions");
  $("planPrice").value = d.settings.price;
  $("planTrial").value = d.settings.trialDays;
  const paid = d.payments.filter((p) => p.status === "success");
  const total = paid.reduce((s, p) => s + p.amount, 0);
  tiles("subTiles", [
    ["Active subscribers", d.active.length, `${rupees(d.settings.price)} a month each`],
    ["Trials ending in 3 days", d.trialsEnding.length, "Likely to subscribe soon"],
    ["Plans ending in 5 days", d.renewalsDue.length, "Due to pay again"],
  ]);
  const subRow = (u) => `<tr><td>${userCell(u)}</td><td>${fmtDate(u.plan_ends_at)}</td><td class="num">${rupees(u.paid_total)}</td><td>${actionSelect(u)}</td></tr>`;
  $("activeTable").innerHTML = `<thead><tr><th>User</th><th>Plan ends</th><th class="num">Paid so far</th><th></th></tr></thead>
    <tbody>${d.active.map(subRow).join("") || `<tr><td colspan="4" class="muted">No active subscribers yet.</td></tr>`}</tbody>`;
  $("trialTable").innerHTML = `<thead><tr><th>User</th><th>Trial ends</th></tr></thead>
    <tbody>${d.trialsEnding.map((u) => `<tr><td>${userCell(u)}</td><td>${fmtTime(u.trial_ends_at)}</td></tr>`).join("") || `<tr><td colspan="2" class="muted">None.</td></tr>`}</tbody>`;
  $("renewTable").innerHTML = `<thead><tr><th>User</th><th>Plan ends</th></tr></thead>
    <tbody>${d.renewalsDue.map((u) => `<tr><td>${userCell(u)}</td><td>${fmtDate(u.plan_ends_at)}</td></tr>`).join("") || `<tr><td colspan="2" class="muted">None.</td></tr>`}</tbody>`;
  $("paySummary").textContent = `${paid.length} successful payments, ${rupees(total)} in total. These are test payments until a real payment gateway is added.`;
  $("paysTable").innerHTML = `<thead><tr><th>Date</th><th>User</th><th>Order</th><th>Method</th><th class="num">Amount</th><th>Status</th></tr></thead>
    <tbody>${d.payments.map((p) => `<tr><td>${fmtDate(p.paid_at || p.created_at)}</td><td>@${esc(p.username)}</td><td class="mono">${esc(p.order_id)}</td>
      <td>${esc({ "test-upi": "UPI (test)", "test-card": "Card (test)", test: "Test" }[p.method] || p.method)}</td><td class="num">${rupees(p.amount)}</td>
      <td><span class="pill ${p.status}">${p.status === "success" ? "Paid" : "Failed"}</span></td></tr>`).join("") || `<tr><td colspan="6" class="muted">No payments yet.</td></tr>`}</tbody>`;
  bindActions($("activeTable"), loadSubs);
}

/* ---------- Recipe Management ---------- */

let recipes = [];
let editingRecipe = null;

async function loadRecipes() {
  const q = encodeURIComponent($("recipeSearch").value.trim());
  recipes = (await api(`recipes?q=${q}`)).recipes;
  $("recipesTable").innerHTML = `<thead><tr><th>Recipe</th><th>Region</th><th>Meal</th><th class="num">Time</th><th>Ingredients</th><th>Shown</th><th></th></tr></thead>
    <tbody>${recipes.map((r, k) => `<tr class="${r.isActive ? "" : "dim"}"><td><b>${esc(r.name)}</b><br><small class="muted" lang="ml">${esc(r.ml)}</small></td>
      <td>${esc(r.region)}</td><td>${esc(r.meal)}</td><td class="num">${r.prep + r.cook} min</td>
      <td>${r.ingredients.length}${r.unknown.length ? ` <span class="pill expired" title="Not in the ingredient list: ${esc(r.unknown.join(", "))}">${r.unknown.length} unknown</span>` : ""}</td>
      <td>${r.isActive ? `<span class="pill success">Shown</span>` : `<span class="pill">Hidden</span>`}</td>
      <td class="row-acts"><button type="button" class="mini" data-edit="${k}">Edit</button>
        <button type="button" class="mini" data-toggle="${k}">${r.isActive ? "Hide" : "Show"}</button>
        <button type="button" class="mini danger" data-del="${k}">Delete</button></td></tr>`).join("") || `<tr><td colspan="7" class="muted">No recipes found.</td></tr>`}</tbody>`;
  $("recipesTable").querySelectorAll("[data-edit]").forEach((b) => { b.onclick = () => openRecipeEditor(recipes[Number(b.dataset.edit)]); });
  $("recipesTable").querySelectorAll("[data-toggle]").forEach((b) => {
    b.onclick = async () => { const r = recipes[Number(b.dataset.toggle)]; await api("recipes/action", { id: r.id, op: r.isActive ? "hide" : "show" }); loadRecipes(); };
  });
  $("recipesTable").querySelectorAll("[data-del]").forEach((b) => {
    b.onclick = async () => {
      const r = recipes[Number(b.dataset.del)];
      if (!confirm(`Delete "${r.name}"? Users who saved it will see that it was removed.`)) return;
      await api("recipes/action", { id: r.id, op: "delete" });
      toast("Recipe deleted.");
      loadRecipes();
    };
  });
}

function ingRow(row = ["", "", null]) {
  const div = document.createElement("div");
  div.className = "ing-row";
  div.innerHTML = `<input class="i-name" placeholder="Ingredient, e.g. Shallots" value="${esc(row[0])}" aria-label="Ingredient">
    <input class="i-qty" placeholder="Quantity, e.g. 10" value="${esc(row[1])}" aria-label="Quantity">
    <label class="check"><input type="checkbox" class="i-opt" ${row[2] ? "checked" : ""}> Optional</label>
    <button type="button" class="chip-x" aria-label="Remove ingredient">×</button>`;
  div.querySelector(".chip-x").onclick = () => div.remove();
  return div;
}

function openRecipeEditor(r) {
  editingRecipe = r || null;
  $("recipeDlgTitle").textContent = r ? `Edit ${r.name}` : "Add recipe";
  $("rName").value = r?.name || "";
  $("rMl").value = r?.ml || "";
  $("rRegion").value = r?.region || "Kerala";
  $("rMeal").value = r?.meal || "";
  $("rServes").value = r?.serves || 2;
  $("rLevel").value = r?.level || "Easy";
  $("rPrep").value = r?.prep ?? 10;
  $("rCook").value = r?.cook ?? 15;
  $("rServe").value = r?.serveWith || "";
  $("rTip").value = r?.tip || "";
  $("rSteps").value = (r?.steps || []).join("\n");
  $("rActive").checked = r ? r.isActive : true;
  $("rMsg").textContent = r && r.unknown.length ? `Not in the ingredient list yet: ${r.unknown.join(", ")}. Add them in Ingredient Management so matching works.` : "";
  const box = $("rIngs");
  box.innerHTML = "";
  (r?.ingredients?.length ? r.ingredients : [["", ""], ["", ""], ["", ""]]).forEach((row) => box.appendChild(ingRow(row)));
  $("recipeDlg").showModal();
}

async function saveRecipe(e) {
  e.preventDefault();
  const ingredients = [...$("rIngs").querySelectorAll(".ing-row")].map((d) => [d.querySelector(".i-name").value.trim(), d.querySelector(".i-qty").value.trim(), d.querySelector(".i-opt").checked])
    .filter((row) => row[0]);
  try {
    const res = await api("recipes/save", {
      id: editingRecipe?.id, name: $("rName").value, ml: $("rMl").value, region: $("rRegion").value, meal: $("rMeal").value,
      serves: $("rServes").value, level: $("rLevel").value, prep: $("rPrep").value, cook: $("rCook").value,
      serveWith: $("rServe").value, tip: $("rTip").value, steps: $("rSteps").value.split("\n"), ingredients, isActive: $("rActive").checked,
    });
    $("recipeDlg").close();
    toast(res.recipe.unknown.length ? `Saved. ${res.recipe.unknown.length} ingredient(s) aren't in the ingredient list yet.` : "Recipe saved. Users see it straight away.");
    loadRecipes();
  } catch (err) { $("rMsg").textContent = err.message; }
}

/* ---------- Ingredient Management ---------- */

let ingredients = [];
let editingIng = null;

async function loadIngredients() {
  const q = encodeURIComponent($("ingSearch").value.trim());
  ingredients = (await api(`ingredients?q=${q}`)).ingredients;
  $("ingTable").innerHTML = `<thead><tr><th>English</th><th>Malayalam</th><th>Manglish</th><th>Other names</th><th>Type</th><th class="num">In recipes</th><th></th></tr></thead>
    <tbody>${ingredients.map((i, k) => `<tr><td><b>${esc(i.name)}</b><br><small class="muted mono">${esc(i.key)}</small></td><td lang="ml">${esc(i.ml)}</td><td>${esc(i.mg)}</td>
      <td class="wrap-cell"><small>${esc(i.aliases)}</small></td>
      <td>${i.isStaple ? `<span class="pill">Kitchen basic</span>` : ""}${i.isNonveg ? ` <span class="pill expired">Non-veg</span>` : ""}${i.swaps.length ? ` <span class="pill success">${i.swaps.length} swap${i.swaps.length === 1 ? "" : "s"}</span>` : ""}</td>
      <td class="num">${i.usedIn}</td>
      <td class="row-acts"><button type="button" class="mini" data-edit="${k}">Edit</button><button type="button" class="mini danger" data-del="${k}">Delete</button></td></tr>`).join("")
      || `<tr><td colspan="7" class="muted">No ingredients found.</td></tr>`}</tbody>`;
  $("ingTable").querySelectorAll("[data-edit]").forEach((b) => { b.onclick = () => openIngEditor(ingredients[Number(b.dataset.edit)]); });
  $("ingTable").querySelectorAll("[data-del]").forEach((b) => {
    b.onclick = async () => {
      const i = ingredients[Number(b.dataset.del)];
      if (!confirm(`Delete ${i.name}?`)) return;
      try { await api("ingredients/delete", { id: i.id }); toast("Ingredient deleted."); loadIngredients(); } catch (err) { toast(err.message); }
    };
  });
}

function openIngEditor(i) {
  editingIng = i || null;
  $("ingDlgTitle").textContent = i ? `Edit ${i.name}` : "Add ingredient";
  $("iName").value = i?.name || "";
  $("iMl").value = i?.ml || "";
  $("iMg").value = i?.mg || "";
  $("iAliases").value = i?.aliases || "";
  $("iStaple").checked = !!i?.isStaple;
  $("iNonveg").checked = !!i?.isNonveg;
  $("iSubs").value = i?.subs || "";
  $("iSwaps").value = (i?.swaps || []).map((s) => `${s.key}: ${s.note}`).join("\n");
  $("iMsg").textContent = "";
  $("ingDlg").showModal();
}

async function saveIngredient(e) {
  e.preventDefault();
  try {
    await api("ingredients/save", {
      id: editingIng?.id, name: $("iName").value, ml: $("iMl").value, mg: $("iMg").value, aliases: $("iAliases").value,
      isStaple: $("iStaple").checked, isNonveg: $("iNonveg").checked, subs: $("iSubs").value, swaps: $("iSwaps").value,
    });
    $("ingDlg").close();
    toast("Ingredient saved. Users can type it straight away.");
    loadIngredients();
  } catch (err) { $("iMsg").textContent = err.message; }
}

/* ---------- AI Monitoring ---------- */

async function loadAi() {
  const d = await api("ai");
  const s = d.summary;
  $("aiStatus").textContent = d.enabled ? "AI Chef is switched on." : "AI Chef is switched off: no GEMINI_API_KEY is set. Users only see the built-in recipes.";
  tiles("aiTiles", [
    ["Requests today", s.today, `${s.week} in the last 7 days`],
    ["Success rate (7 days)", s.successRate === null ? "–" : s.successRate + "%", "Requests that got an answer"],
    ["Average response time", s.avgLatency === null ? "–" : (s.avgLatency / 1000).toFixed(1) + " s", "Successful requests"],
    ["AI dishes kept", s.keptRate === null ? "–" : s.keptRate + "%", "Passed the app's own check"],
    ["Shown as 'only with what you have'", s.exactShare === null ? "–" : s.exactShare + "%", "The rest needed 1 or 2 items, or were dropped"],
  ]);
  bars("aiBars", d.perDay, "count");
  $("aiTable").innerHTML = `<thead><tr><th>When</th><th>User</th><th>Items sent</th><th>Result</th><th class="num">Time</th><th class="num">From AI</th><th class="num">Kept</th></tr></thead>
    <tbody>${d.logs.map((l) => `<tr><td>${fmtTime(l.when)}</td><td>@${esc(l.user)}</td><td class="wrap-cell"><small>${esc(l.items)}</small></td>
      <td>${l.ok ? `<span class="pill success">OK</span> <small class="muted">${esc(l.model)}</small>` : `<span class="pill failed">Error</span> <small>${esc(l.error)}</small>`}</td>
      <td class="num">${(l.latency / 1000).toFixed(1)} s</td><td class="num">${l.returned}</td><td class="num">${l.exact + l.close}</td></tr>`).join("")
      || `<tr><td colspan="7" class="muted">No AI requests yet.</td></tr>`}</tbody>`;
}

/* ---------- Feedback Management ---------- */

let fbFilter = "all";

async function loadFeedback() {
  const d = await api(`feedback?status=${fbFilter}`);
  $("fbSummary").textContent = `${d.counts.new} new, ${d.counts.in_progress} in progress, ${d.counts.resolved} resolved.` + (d.avgRating ? ` Average rating ${d.avgRating} out of 5.` : "");
  $("fbBadge").hidden = !d.counts.new;
  $("fbBadge").textContent = d.counts.new;
  $("fbList").innerHTML = d.feedback.length ? d.feedback.map((f) => `<div class="fb-card" data-id="${f.id}">
      <div class="fb-head"><b>@${esc(f.user)}</b><span class="stars">${"★".repeat(f.rating)}${"☆".repeat(5 - f.rating)}</span><span class="pill">${esc(f.category)}</span><span class="muted small">${fmtTime(f.createdAt)}</span></div>
      <p>${esc(f.message)}</p>
      <textarea class="fb-reply-in" rows="2" placeholder="Write a reply the user will see in their account" aria-label="Reply">${esc(f.reply)}</textarea>
      <div class="fb-foot"><select class="fb-status" aria-label="Status">
        ${[["new", "New"], ["in_progress", "In progress"], ["resolved", "Resolved"]].map(([v, l]) => `<option value="${v}" ${f.status === v ? "selected" : ""}>${l}</option>`).join("")}</select>
        <button type="button" class="btn-sm primary fb-save">Save</button>${f.repliedAt ? `<span class="muted small">Replied ${fmtTime(f.repliedAt)}</span>` : ""}</div>
    </div>`).join("") : `<div class="empty">No feedback here.</div>`;
  $("fbList").querySelectorAll(".fb-card").forEach((c) => {
    c.querySelector(".fb-save").onclick = async () => {
      await api("feedback/reply", { id: Number(c.dataset.id), reply: c.querySelector(".fb-reply-in").value, status: c.querySelector(".fb-status").value });
      toast("Saved.");
      loadFeedback();
    };
  });
}

/* ---------- Reports ---------- */

async function loadReport() {
  if (!$("repFrom").value) {
    const to = new Date(); const from = new Date(); from.setDate(from.getDate() - 29);
    $("repFrom").value = iso(from); $("repTo").value = iso(to);
  }
  const range = `from=${$("repFrom").value}&to=${$("repTo").value}`;
  const d = await api(`report?${range}`);
  const s = d.summary;
  tiles("repTiles", [
    ["New users", s.newUsers], ["Revenue", rupees(s.revenue), `${s.payments} payments, ${s.failedPayments} failed`],
    ["Searches", s.searches], ["AI Chef requests", s.aiCalls, `${s.aiErrors} errors`],
    ["Feedback", s.feedback, s.avgRating ? `Average rating ${s.avgRating}` : ""],
  ]);
  bars("repBars", d.revenueByDay, "amount", rupees);
  $("downloads").querySelectorAll("a").forEach((a) => { a.href = `/api/admin/export/${a.dataset.kind}?${range}`; });
}

/* ---------- Tabs and start ---------- */

const loaders = { dashboard: loadDashboard, users: loadUsers, subs: loadSubs, recipes: loadRecipes, ingredients: loadIngredients, ai: loadAi, feedback: loadFeedback, reports: loadReport };

async function show(tab) {
  document.querySelectorAll(".side-btn").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
  for (const t of Object.keys(loaders)) $("tab-" + t).hidden = t !== tab;
  try { await loaders[tab](); } catch (err) { toast(err.message); }
}

const debounce = (fn) => { let t; return () => { clearTimeout(t); t = setTimeout(fn, 250); }; };

{
  document.querySelectorAll(".side-btn").forEach((b) => { b.onclick = () => show(b.dataset.tab); });
  document.querySelectorAll("#userFilter .f-btn").forEach((b) => {
    b.onclick = () => { userFilter = b.dataset.status; document.querySelectorAll("#userFilter .f-btn").forEach((x) => x.classList.toggle("on", x === b)); loadUsers(); };
  });
  document.querySelectorAll("#fbFilter .f-btn").forEach((b) => {
    b.onclick = () => { fbFilter = b.dataset.status; document.querySelectorAll("#fbFilter .f-btn").forEach((x) => x.classList.toggle("on", x === b)); loadFeedback(); };
  });
  $("userSearch").addEventListener("input", debounce(loadUsers));
  $("recipeSearch").addEventListener("input", debounce(loadRecipes));
  $("ingSearch").addEventListener("input", debounce(loadIngredients));
  $("newRecipe").onclick = () => openRecipeEditor(null);
  $("rAddIng").onclick = () => $("rIngs").appendChild(ingRow());
  $("recipeForm").onsubmit = saveRecipe;
  $("newIng").onclick = () => openIngEditor(null);
  $("ingForm").onsubmit = saveIngredient;
  $("planForm").onsubmit = async (e) => {
    e.preventDefault();
    try { await api("settings", { price: $("planPrice").value, trialDays: $("planTrial").value }); toast("Plan settings saved."); loadSubs(); } catch (err) { toast(err.message); }
  };
  $("reportForm").onsubmit = (e) => { e.preventDefault(); loadReport(); };
  document.querySelectorAll("dialog").forEach((d) => {
    d.addEventListener("click", (e) => { if (e.target === d || e.target.closest("[data-close]")) d.close(); });
  });

  const openPanel = () => {
    $("adminLogin").hidden = true;
    $("nav").hidden = false;
    $("adminLogout").hidden = false;
    $("djangoLink").hidden = false;
    show("dashboard");
  };
  const showLogin = () => {
    $("nav").hidden = true;
    $("adminLogout").hidden = true;
    $("djangoLink").hidden = true;
    for (const t of Object.keys(loaders)) $("tab-" + t).hidden = true;
    $("adminLogin").hidden = false;
    $("adminUser").focus();
  };
  $("adminLoginForm").onsubmit = async (e) => {
    e.preventDefault();
    $("adminLoginMsg").textContent = "";
    $("adminLoginBtn").disabled = true;
    try {
      await api("login", { username: $("adminUser").value, password: $("adminPass").value });
      $("adminPass").value = "";
      openPanel();
    } catch (err) {
      $("adminLoginMsg").textContent = err.message;
    } finally {
      $("adminLoginBtn").disabled = false;
    }
  };
  $("adminLogout").onclick = async () => {
    await fetch("/api/auth/logout", { method: "POST", headers: { "X-CSRFToken": csrf() } });
    showLogin();
  };

  api("stats")
    .then(() => { $("loading").remove(); openPanel(); })
    .catch((err) => {
      $("loading").remove();
      if (err.status === 401 || err.status === 403) showLogin();
      else { $("main").insertAdjacentHTML("afterbegin", `<p class="muted">${esc(err.message)}</p>`); }
    });
}
