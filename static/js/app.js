/* =====================================================================
   ADUKALA AI: THE PAGE
   Login, item list, kitchen check, results, recipe view, subscription.
   Everything clever happens in the Django back end (kitchen/engine.py):
   the page only sends what the user typed and shows what comes back.
   ===================================================================== */

const state = {
  user: null,
  recipes: [],        // all built-in recipes (from the server)
  items: [],          // exactly what the user typed, e.g. "3 onions"
  checked: [],        // the server's check of each typed item
  warnings: [],       // warnings about the list as a whole
  local: null,        // { exact, close } from the built-in recipes
  ai: null,           // { exact, close } from the AI Chef, already verified by the server
  aiItems: [],        // the AI's opinion on each typed item
  aiState: "idle",    // idle | loading | done | error | off
  aiError: "",
  filter: "all",
  searched: false,
  showAll: false,
  locked: false,      // trial over and not subscribed
  order: null,        // current checkout order
  kitchen: [],        // My Kitchen items
  current: null,      // the recipe open in the recipe view, with the user's changes
  view: "cook",
};

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pantryOn = () => $("pantryToggle").checked;
const fmtDate = (d) => d ? new Date(d).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "";

/* ---------------- Talking to the server ---------------- */

// Django needs the CSRF token on every POST
const csrf = () => (document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/) || [])[1] || "";

async function api(path, body) {
  const res = await fetch("/api/" + path, body === undefined ? { credentials: "same-origin" } : {
    method: "POST", credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() }, body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && !path.startsWith("auth/")) { showAuth(); throw new Error(data.error || "Please log in."); }
  if (res.status === 402) { lockApp(); throw Object.assign(new Error(data.error), { locked: true }); }
  if (!res.ok) throw new Error(data.error || `Something went wrong (${res.status}).`);
  return data;
}

function toast(text) {
  const t = $("toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.hidden = true; }, 3500);
}

/* ---------------- Login and sign up ---------------- */

let authMode = "signup";

function showAuth() {
  state.user = null;
  $("appView").hidden = true;
  $("mainNav").hidden = true;
  $("userBox").hidden = true;
  $("authView").hidden = false;
}

function setAuthMode(mode) {
  authMode = mode;
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t.dataset.mode === mode));
  $("nameFld").hidden = mode === "login";
  $("fPass").autocomplete = mode === "login" ? "current-password" : "new-password";
  $("authSubmit").textContent = mode === "login" ? "Log in" : "Start free trial";
  $("authMsg").textContent = "";
}

async function submitAuth(e) {
  e.preventDefault();
  const btn = $("authSubmit");
  btn.disabled = true;
  $("authMsg").textContent = "";
  try {
    const data = await api("auth/" + authMode, {
      name: $("fName").value, username: $("fUser").value, password: $("fPass").value,
    });
    $("fPass").value = "";
    await enterApp(data.user);
    if (authMode === "signup") toast(`Welcome! Your ${data.user.trialDays}-day free trial has started.`);
  } catch (err) {
    $("authMsg").textContent = err.message;
  } finally {
    btn.disabled = false;
  }
}

async function enterApp(user) {
  setUser(user);
  $("authView").hidden = true;
  $("appView").hidden = false;
  $("mainNav").hidden = false;
  state.locked = false;
  try {
    const data = await api("recipes");
    state.recipes = data.recipes;
  } catch (err) {
    if (!err.locked) $("resultsBody").innerHTML = `<div class="empty">${esc(err.message)}</div>`;
    return;
  }
  renderResults();
  loadKitchen().catch(() => {});
  loadShoppingCount().catch(() => {});
}

function setUser(user) {
  state.user = user;
  $("userBox").hidden = false;
  $("acctBtn").textContent = user.name || user.username;
  const badge = $("planBadge");
  const left = user.daysLeft === 1 ? "1 day left" : `${user.daysLeft} days left`;
  const text = { active: `Subscribed till ${fmtDate(user.planEndsAt)}`, trial: `Free trial: ${left}`, expired: "Trial ended", blocked: "Blocked" }[user.status];
  badge.textContent = user.isAdmin && user.status === "expired" ? "Admin" : text;
  badge.className = "plan-badge " + user.status;
  $("subBtn").hidden = user.status === "active" || user.isAdmin;
  document.querySelectorAll("[data-price]").forEach((el) => { el.textContent = user.price; });
}

async function logout() {
  try { await api("auth/logout", {}); } catch { /* ignore */ }
  $("acctDlg").close();
  state.items = [];
  state.searched = false;
  refreshChecks();
  showAuth();
  setAuthMode("login");
}

/* ---------------- Paywall ---------------- */

function lockApp() {
  state.locked = true;
  if (state.view !== "cook") showView("cook");
  $("resultsTitle").textContent = "Your free trial has ended";
  $("resultsBody").innerHTML = `<div class="paywall">
      <h3>Keep cooking with Adukala AI</h3>
      <p>Your free trial is over. Subscribe for ₹${esc(state.user?.price ?? 100)} a month to search recipes and use the AI Chef again.</p>
      <button type="button" class="btn" id="wallBtn">Subscribe for ₹${esc(state.user?.price ?? 100)} / month</button>
    </div>`;
  $("wallBtn").onclick = openCheckout;
}

/* ---------------- Dummy checkout ---------------- */

async function openCheckout() {
  $("payMsg").textContent = "";
  $("payOrder").textContent = "Creating your order…";
  $("payBtn").disabled = true;
  $("payDlg").showModal();
  try {
    state.order = await api("pay/checkout", {});
    $("payPrice").textContent = state.order.amount;
    $("payBtn").textContent = `Pay ₹${state.order.amount}`;
    $("payOrder").textContent = `Order ${state.order.orderId}. Gives ${state.order.days} days of access.`;
    $("payBtn").onclick = () => confirmPayment("success");
    $("payBtn").disabled = false;
  } catch (err) {
    $("payOrder").textContent = "";
    $("payMsg").textContent = err.message;
  }
}

async function confirmPayment(outcome) {
  if (!state.order) return;
  const method = document.querySelector("input[name=method]:checked").value;
  $("payBtn").disabled = true;
  $("payBtn").textContent = "Processing…";
  try {
    const data = await api("pay/confirm", { orderId: state.order.orderId, outcome, method });
    state.order = null;
    if (!data.ok) {
      $("payMsg").textContent = data.message;
      $("payBtn").textContent = "Try again";
      $("payBtn").disabled = false;
      $("payBtn").onclick = openCheckout;
      return;
    }
    $("payDlg").close();
    toast(`Payment successful. Subscribed till ${fmtDate(data.user.planEndsAt)}.`);
    await enterApp(data.user);
  } catch (err) {
    $("payMsg").textContent = err.message;
    $("payBtn").textContent = "Try again";
    $("payBtn").onclick = openCheckout;
    $("payBtn").disabled = false;
  }
}

/* ---------------- My account ---------------- */

async function openAccount() {
  const u = state.user;
  const plan = {
    active: `Subscribed. Your plan runs till <b>${fmtDate(u.planEndsAt)}</b>.`,
    trial: `Free trial. It ends on <b>${fmtDate(u.trialEndsAt)}</b>.`,
    expired: "Your free trial has ended.",
    blocked: "This account is blocked.",
  }[u.status];
  $("acctBody").innerHTML = `
    <h2 id="acctTitle">${esc(u.name || u.username)}</h2>
    <p class="muted">@${esc(u.username)}</p>
    <div class="plan-box"><div>${plan}</div>
      ${u.status !== "blocked" ? `<button type="button" class="btn-sm primary" id="acctSub">${u.status === "active" ? "Add another month" : `Subscribe for ₹${esc(u.price)}`}</button>` : ""}</div>
    <h3>Payments</h3>
    <div id="payHist" class="muted">Loading…</div>
    <h3>Feedback</h3>
    <form id="fbForm" class="fb-form">
      <div class="fb-row">
        <label>How do you like Adukala AI?
          <select id="fbRating"><option value="5">5 - Love it</option><option value="4">4 - Good</option><option value="3">3 - Okay</option><option value="2">2 - Not great</option><option value="1">1 - Poor</option></select></label>
        <label>Type
          <select id="fbCat"><option value="suggestion">Suggestion</option><option value="problem">Problem</option><option value="recipe">Recipe request</option><option value="other">Other</option></select></label>
      </div>
      <textarea id="fbMsg" rows="3" maxlength="2000" placeholder="Tell us what you think, or a dish you want us to add" aria-label="Feedback"></textarea>
      <button type="submit" class="btn-sm primary">Send feedback</button>
    </form>
    <p class="form-msg" id="fbErr" role="alert"></p>
    <div id="fbList"></div>
    <h3>Change password</h3>
    <form id="pwForm" class="pw-form">
      <input type="password" id="pwOld" placeholder="Current password" autocomplete="current-password" aria-label="Current password">
      <input type="password" id="pwNew" placeholder="New password (6+ characters)" autocomplete="new-password" aria-label="New password">
      <button type="submit" class="btn-sm">Update</button>
    </form>
    <p class="form-msg" id="pwMsg" role="alert"></p>
    <div class="acct-foot">
      ${u.isAdmin ? `<a class="btn-sm" href="/admin-panel/">Open admin panel</a>` : ""}
      <button type="button" class="btn-sm" id="logoutBtn">Log out</button>
    </div>`;
  $("acctDlg").showModal();
  const sub = $("acctSub");
  if (sub) sub.onclick = () => { $("acctDlg").close(); openCheckout(); };
  $("logoutBtn").onclick = logout;
  $("pwForm").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("auth/password", { current: $("pwOld").value, next: $("pwNew").value });
      $("pwMsg").textContent = "";
      $("pwOld").value = $("pwNew").value = "";
      toast("Password updated.");
    } catch (err) { $("pwMsg").textContent = err.message; }
  };
  $("fbForm").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("feedback/add", { rating: $("fbRating").value, category: $("fbCat").value, message: $("fbMsg").value });
      $("fbMsg").value = "";
      $("fbErr").textContent = "";
      toast("Thanks! Your feedback was sent.");
      loadMyFeedback();
    } catch (err) { $("fbErr").textContent = err.message; }
  };
  loadMyFeedback();
  try {
    const { payments } = await api("pay/history");
    $("payHist").innerHTML = payments.length
      ? `<table class="mini-table"><tbody>${payments.map((p) => `<tr><td>${fmtDate(p.paid_at || p.created_at)}</td><td>₹${p.amount}</td><td><span class="pill ${p.status}">${p.status === "success" ? "Paid" : "Failed"}</span></td></tr>`).join("")}</tbody></table>`
      : "No payments yet.";
  } catch (err) { $("payHist").textContent = err.message; }
}

/* ---------------- Your items (checked by the server) ---------------- */

function addItems(text) {
  const parts = String(text).split(/,|\band\b|\n|;/i).map((s) => s.trim()).filter(Boolean);
  for (const p of parts) {
    if (state.items.length >= 20) { $("formMsg").textContent = "20 items at most."; break; }
    if (!state.items.some((x) => x.toLowerCase() === p.toLowerCase())) state.items.push(p.slice(0, 40));
  }
  refreshChecks();
}

function removeItem(i) {
  state.items.splice(i, 1);
  refreshChecks();
}

function replaceItem(i, fixRaw) {
  state.items[i] = fixRaw;
  refreshChecks();
}

const CHIP_CLASS = { typo: "warn", unknown: "warn", duplicate: "warn", foreign: "bad", not_food: "bad", blocked: "bad" };
let checkId = 0;

// Ask the server to check the list. Chips show straight away, notes follow a moment later.
async function refreshChecks() {
  renderChips();
  const id = ++checkId;
  if (!state.items.length) { state.checked = []; state.warnings = []; renderChips(); renderChecks(); return; }
  if (!state.user) return;
  try {
    const data = await api("check", { items: state.items });
    if (id !== checkId) return;
    state.checked = data.checked;
    state.warnings = data.warnings;
    if (state.checked.some((c) => c.status === "blocked")) {
      state.items = state.items.filter((_, i) => state.checked[i].status !== "blocked");
      $("formMsg").textContent = "Some words were removed. Please list only kitchen items.";
      return refreshChecks();
    }
  } catch { return; }
  renderChips();
  renderChecks();
}

const sameText = (a, b) => String(a).trim().toLowerCase() === String(b).trim().toLowerCase();
const aiOpinion = (c) => state.aiItems.find((x) => sameText(x.input, c.raw));

function chipClass(c) {
  if (!c) return "";
  const a = aiOpinion(c);
  if (a && ["unknown", "typo"].includes(c.status)) {
    if (a.status === "ok") return "";
    if (["not_food", "inappropriate", "foreign"].includes(a.status)) return "bad";
  }
  return CHIP_CLASS[c.status] || "";
}

function renderChips() {
  $("saveKitchenBtn").hidden = !state.items.length;
  $("chips").innerHTML = state.items.map((raw, i) => {
    const c = state.checked[i] && sameText(state.checked[i].raw, raw) ? state.checked[i] : null;
    return `<li class="chip ${chipClass(c)}">${esc(raw)}<button type="button" class="chip-x" data-i="${i}" aria-label="Remove ${esc(raw)}">×</button></li>`;
  }).join("");
  $("ingInput").placeholder = state.items.length ? "Add another item" : "Type an item and press Enter";
  $("clearBtn").hidden = !state.items.length;
}

function renderChecks() {
  const rows = [];
  state.checked.forEach((c, i) => {
    const a = aiOpinion(c);
    const rm = ["", "Remove", `rm:${i}`];
    if (c.status === "typo") {
      rows.push(row("warn", `<b>${esc(c.raw)}</b>: ${esc(c.note)}`, [["go", `Use ${c.fix}`, `fix:${i}:${c.fixRaw}`], rm]));
    } else if (c.status === "unknown") {
      if (a && a.status === "ok") rows.push(row("info", `<b>${esc(c.raw)}</b> recognised as ${esc(a.name)}${a.ml ? ` (<span lang="ml">${esc(a.ml)}</span>)` : ""}.`, []));
      else if (a && ["not_food", "inappropriate"].includes(a.status)) rows.push(row("bad", `<b>${esc(c.raw)}</b>: ${esc(a.note || "not a kitchen item.")}`, [rm]));
      else if (a && a.fix) rows.push(row("warn", `<b>${esc(c.raw)}</b>: did you mean ${esc(a.fix)}?`, [["go", `Use ${a.fix}`, `fix:${i}:${a.fix}`], rm]));
      else rows.push(row("warn", `<b>${esc(c.raw)}</b>: ${esc(c.note)}`, [rm]));
    } else if (c.status === "foreign") {
      rows.push(row("bad", `<b>${esc(c.raw)}</b>: ${esc(c.note)}`, [...(c.fix ? [["go", `Use ${c.fix}`, `fix:${i}:${c.fixRaw}`]] : []), rm]));
    } else if (c.status === "not_food" || c.status === "duplicate") {
      rows.push(row(c.status === "duplicate" ? "warn" : "bad", esc(c.note), [rm]));
    }
    if (a && a.note && a.status === "ok" && c.status === "ok") rows.push(row("info", `<b>${esc(c.raw)}</b>: ${esc(a.note)}`, []));
  });
  for (const w of state.warnings) rows.push(row("warn", esc(w), []));

  const box = $("checks");
  box.hidden = !rows.length;
  box.innerHTML = rows.join("");
  box.querySelectorAll("[data-act]").forEach((b) => {
    b.onclick = () => {
      const [act, i, ...fix] = b.dataset.act.split(":");
      if (act === "rm") removeItem(Number(i)); else replaceItem(Number(i), fix.join(":"));
    };
  });
}

function row(kind, html, buttons) {
  const acts = buttons.length
    ? `<div class="acts">${buttons.map(([cls, label, act]) => `<button type="button" class="mini ${cls}" data-act="${esc(act)}">${esc(label)}</button>`).join("")}</div>`
    : "";
  return `<div class="check-row"><span class="dot ${kind}" aria-hidden="true"></span><span>${html}</span>${acts}</div>`;
}

/* ---------------- Cards and results ---------------- */

let shown = [];   // recipes currently on screen, so a click can find them

function card(r) {
  const idx = shown.push(r) - 1;
  let status = "";
  if (state.searched && r.missing) {
    const short = r.shortages && r.shortages.length ? `<span class="short">Enough for ${r.servesNow} with what you have</span>` : "";
    const swap = r.swaps && r.swaps.length ? `<span class="swap">Or swap: use your ${esc(r.swaps.map((w) => w.use.toLowerCase()).join(", "))}</span>` : "";
    status = r.missing.length
      ? `<div class="status need">Need ${esc(r.missingLocal.join(", ").toLowerCase())}${swap}${short}</div>`
      : `<div class="status ok">Nothing else needed${r.usesAll ? `<span class="badge-all">Uses all your items</span>` : ""}${short}</div>`;
    if (r.usesExpiring && r.usesExpiring.length) status = `<span class="exp-tag">Uses ${esc(r.usesExpiring.join(", ").toLowerCase())} before it expires</span>` + status;
  }
  return `<button class="card" type="button" data-i="${idx}">
    <div class="card-top"><i class="vm ${r.veg ? "veg" : "nonveg"}" title="${r.veg ? "Veg" : "Non-veg"}"></i><span>${esc(r.region || "Kerala")}</span><span>${esc(r.meal || "")}</span>${r.ai ? `<span class="ai">AI Chef</span>` : ""}</div>
    <h4>${esc(r.name)}</h4>
    ${r.ml ? `<p class="ml-name" lang="ml">${esc(r.ml)}</p>` : ""}
    <div class="meta"><span>${r.time.total} min</span><span>Serves ${r.serves}</span><span>${esc(r.level)}</span></div>
    ${status}
  </button>`;
}

const filtered = (list) => list.filter((r) => state.filter === "all" || (state.filter === "veg") === r.veg);
const grid = (list) => `<div class="grid">${list.map(card).join("")}</div>`;
const skeleton = (n) => `<div class="grid">${Array.from({ length: n }, () => `<div class="skel"></div>`).join("")}</div>`;

function renderResults() {
  if (state.locked) return lockApp();
  shown = [];
  const body = $("resultsBody");
  if (!state.searched) {
    const list = filtered(state.recipes);
    $("resultsTitle").textContent = "All recipes";
    body.innerHTML = `<p class="group-desc" style="margin-top:6px">${list.length} Kerala and Indian home recipes. Add your items to see what you can cook.</p>` +
      grid(state.showAll ? list : list.slice(0, 12)) +
      (list.length > 12 ? `<button type="button" class="mini more" id="moreBtn">${state.showAll ? "Show fewer" : `Show all ${list.length}`}</button>` : "");
    const more = $("moreBtn");
    if (more) more.onclick = () => { state.showAll = !state.showAll; renderResults(); };
  } else if (!state.local) {
    $("resultsTitle").textContent = "What you can cook";
    body.innerHTML = skeleton(6);
    return;
  } else {
    const exact = filtered([...state.local.exact, ...(state.ai?.exact || [])]);
    const close = filtered([...state.local.close, ...(state.ai?.close || [])]);
    $("resultsTitle").textContent = "What you can cook";
    body.innerHTML = `
      <section class="group">
        <div class="group-head"><h3>Only with what you have</h3><span class="count">${exact.length}</span></div>
        <p class="group-desc">Uses only your items${pantryOn() ? " and kitchen basics" : ""}. No shopping needed.</p>
        ${exact.length ? grid(exact) : `<div class="empty"><b>No dish uses only these items.</b> See the dishes below that need one or two more things.</div>`}
        ${aiRow()}
      </section>
      <section class="group">
        <div class="group-head"><h3>Add one or two things</h3><span class="count">${close.length}</span></div>
        <p class="group-desc">Buy an item or two and you can make these.</p>
        ${close.length ? grid(close) : `<div class="empty">Nothing close enough. Try adding one or two more items.</div>`}
      </section>`;
  }
  body.querySelectorAll(".card[data-i]").forEach((c) => { c.onclick = () => openRecipe(shown[Number(c.dataset.i)]); });
}

function aiRow() {
  if (state.aiState === "loading") return `<div class="note-row"><span class="spin" aria-hidden="true"></span>AI Chef is looking for more dishes…</div>`;
  if (state.aiState === "error") return `<div class="note-row">AI Chef couldn't help this time: ${esc(state.aiError)}</div>`;
  if (state.aiState === "off") return `<div class="note-row">AI Chef is switched off. Add a Gemini key to turn it on. These are the built-in recipes.</div>`;
  return "";
}

let searchId = 0;

async function findRecipes() {
  const input = $("ingInput");
  if (input.value.trim()) { addItems(input.value); input.value = ""; }
  $("formMsg").textContent = "";
  if (!state.items.length) {
    $("formMsg").textContent = "Add at least one item first.";
    input.focus();
    return;
  }

  const id = ++searchId;
  const body = { items: state.items, pantry: pantryOn() };
  state.searched = true;
  state.local = null;
  state.ai = null;
  state.aiItems = [];
  state.aiState = "idle";
  renderResults();
  if (window.innerWidth < 860) $("results").scrollIntoView({ behavior: "smooth", block: "start" });

  const btn = $("findBtn");
  btn.disabled = true;
  try {
    const data = await api("search", body);
    if (id !== searchId) return;
    state.checked = data.checked;
    state.warnings = data.warnings;
    renderChips();
    renderChecks();
    state.local = { exact: data.exact, close: data.close };
    state.aiState = data.ai ? "loading" : "off";
    renderResults();
    if (data.ai) {
      try {
        const ai = await api("ai", body);
        if (id !== searchId) return;
        state.aiItems = ai.aiItems || [];
        state.ai = ai.off ? null : { exact: ai.exact, close: ai.close };
        state.aiState = ai.off ? "off" : "done";
      } catch (err) {
        state.aiState = "error";
        state.aiError = err.message;
      }
      renderChips();
      renderChecks();
      renderResults();
    }
  } catch (err) {
    if (!err.locked) { $("formMsg").textContent = err.message; state.searched = false; renderResults(); }
  } finally {
    btn.disabled = false;
  }
}

/* ---------------- Recipe view (details, customization, actions) ---------------- */

const FRACTION = { "½": 0.5, "¼": 0.25, "¾": 0.75 };

function fmtNum(n) {
  const whole = Math.floor(n + 0.001);
  const part = n - whole;
  const frac = part > 0.875 ? 1 : part > 0.625 ? 0.75 : part > 0.375 ? 0.5 : part > 0.125 ? 0.25 : 0;
  const w = whole + (frac === 1 ? 1 : 0);
  const f = { 0.25: "¼", 0.5: "½", 0.75: "¾" }[frac] || "";
  return (w ? String(w) : f ? "" : "0") + f;
}

// "1½ tsp" x 2 -> "3 tsp", "4" x 0.5 -> "2". Words like "as needed" stay as they are.
function scaleMeasure(m, factor) {
  if (!m || factor === 1) return m;
  return m.replace(/(\d+(?:\.\d+)?)?\s*([½¼¾])|(\d+(?:\.\d+)?)\/(\d+)|(\d+(?:\.\d+)?)/g, (all, a, fr, num, den, plain) => {
    let v;
    if (fr) v = (a ? Number(a) : 0) + FRACTION[fr];
    else if (num) v = Number(num) / Number(den);
    else v = Number(plain);
    return fmtNum(v * factor);
  });
}

const userKeys = () => new Set([...state.checked.filter((c) => c.key).map((c) => c.key), ...state.kitchen.map((k) => k.key).filter(Boolean)]);
const snap = (r) => (r.ai ? r : undefined);

async function openRecipe(r) {
  state.current = { recipe: r, servings: r.serves, skipped: new Set(), notes: "", favourite: false, cooked: 0, planOpen: false };
  renderRecipe();
  $("dlg").showModal();
  $("dlg").scrollTop = 0;
  try {
    const info = await api("history/view", { recipeId: r.id, snapshot: snap(r) });
    if (!state.current || state.current.recipe !== r) return;
    state.current.favourite = info.favourite;
    state.current.cooked = info.cookedCount;
    if (info.custom) {
      state.current.servings = info.custom.servings || r.serves;
      state.current.skipped = new Set(info.custom.skipped || []);
      state.current.notes = info.custom.notes || "";
    }
    renderRecipe();
  } catch { /* the recipe still shows */ }
}

function renderRecipe() {
  const cur = state.current;
  const r = cur.recipe;
  const pantry = pantryOn();
  const scored = r.missing !== undefined && state.searched;
  const factor = cur.servings / r.serves;
  const mine = userKeys();

  const ings = r.ingredients.map((i, idx) => {
    let kind;
    if (!scored) kind = i.staple && pantry ? "pantry" : i.optional ? "opt" : "plain";
    else kind = i.have ? (i.staple && pantry && !i.sub ? "pantry" : "have") : i.optional ? "opt" : (i.staple && pantry ? "pantry" : "need");
    const label = { have: "You have this", pantry: "Kitchen basic", opt: "Optional", need: "You need this", plain: "Ingredient" }[kind];
    const sym = { have: "✓", pantry: "✓", opt: "", need: "+", plain: "" }[kind];
    // Malayalam first, then the everyday Manglish name and the English word
    const n = i.local || { ml: "", mg: "", en: i.name };
    const main = n.ml || n.mg || i.name;
    const sub = [];
    if (n.ml && n.mg) sub.push(n.mg + (n.en && n.en.toLowerCase() !== n.mg.toLowerCase() ? ` (${n.en.toLowerCase()})` : ""));
    else if (n.ml || n.mg) sub.push(n.en);
    if (i.sub) sub.push(`using your ${i.sub.toLowerCase()}`);
    if (i.optional) sub.push("optional");
    // Ingredient Substitution: swap ideas for items the user doesn't have
    let swap = "";
    if (kind === "need" && i.swapIdeas && i.swapIdeas.length) {
      const has = i.swapIdeas.find((w) => mine.has(w.key));
      const w = has || i.swapIdeas[0];
      swap = `<span class="swap-line${has ? " have" : ""}">${has ? "You have" : "Swap idea:"} <b>${esc(w.use)}</b> <span lang="ml">${esc(w.useMl)}</span>. ${esc(w.note)}</span>`;
    }
    const skipped = cur.skipped.has(i.name);
    return `<li class="${skipped ? "skipped" : ""}"><span class="mark ${kind}" title="${label}" aria-label="${label}">${sym}</span>
      <span class="nm"><span ${n.ml ? 'lang="ml" class="ml-ing"' : ""}>${esc(main)}</span>${sub.length ? `<small>${esc(sub.join(", "))}</small>` : ""}${swap}</span>
      <span class="qty">${esc(scaleMeasure(i.measure, factor))}</span>
      <button type="button" class="skip-btn" data-skip="${idx}" aria-label="${skipped ? "Use" : "Skip"} ${esc(i.name)}">${skipped ? "Undo" : "Skip"}</button></li>`;
  }).join("");

  const steps = r.steps.map((s, k) => `<li><input type="checkbox" id="st${k}"><label for="st${k}"><span>${esc(s)}</span></label></li>`).join("");

  const notes = [];
  if (scored && r.missing.length) notes.push(`<p class="note need"><b>You need:</b> ${esc(r.missingMl.join(", "))}</p>`);
  if (scored && r.shortages && r.shortages.length) {
    const s = r.shortages.map((x) => `${x.name}: you have ${x.have}${x.unit === "count" ? "" : " " + x.unit}, recipe uses ${x.need}${x.unit === "count" ? "" : " " + x.unit}`).join("; ");
    notes.push(`<p class="note short"><b>A little short.</b> ${esc(s)}. Make a smaller batch, enough for about ${r.servesNow}.</p>`);
  }
  if (r.quantityNote) notes.push(`<p class="note short">${esc(r.quantityNote)}</p>`);

  const extra = [];
  if (r.serveWith) extra.push(`<div><b>Serve with</b>${esc(r.serveWith)}</div>`);
  if (r.tip) extra.push(`<div><b>Tip</b>${esc(r.tip)}</div>`);

  const days = Array.from({ length: 14 }, (_, k) => { const d = new Date(); d.setDate(d.getDate() + k); return d; });
  const planForm = cur.planOpen ? `<div class="plan-inline">
      <select id="rvPlanDay" aria-label="Day">${days.map((d, k) => `<option value="${isoDate(d)}">${k === 0 ? "Today" : k === 1 ? "Tomorrow" : d.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" })}</option>`).join("")}</select>
      <select id="rvPlanSlot" aria-label="Meal"><option value="breakfast">Breakfast</option><option value="lunch" selected>Lunch</option><option value="dinner">Dinner</option></select>
      <button type="button" class="btn-sm primary" id="rvPlanAdd">Add</button></div>` : "";

  $("dlgBody").innerHTML = `<div class="rv">
    <div class="rv-meta"><i class="vm ${r.veg ? "veg" : "nonveg"}"></i><span>${r.veg ? "Veg" : "Non-veg"}</span><span>${esc(r.region || "Kerala")}</span><span>${esc(r.meal || "")}</span></div>
    <h2 id="dlgTitle">${esc(r.name)}</h2>
    ${r.ml ? `<p class="ml" lang="ml">${esc(r.ml)}</p>` : ""}
    <div class="rv-actions">
      <button type="button" class="btn-sm${cur.favourite ? " on" : ""}" id="rvFav">${cur.favourite ? "★ Saved" : "☆ Save to favourites"}</button>
      <button type="button" class="btn-sm" id="rvPlan">Add to meal plan</button>
      <button type="button" class="btn-sm" id="rvShop">Add missing to shopping list</button>
      <button type="button" class="btn-sm" id="rvCooked">I cooked this${cur.cooked ? ` (${cur.cooked})` : ""}</button>
    </div>
    ${planForm}
    <div class="facts">
      <div><b>${r.time.total} min</b><small>Total time</small></div>
      <div><b>${r.prep} min</b><small>Prep</small></div>
      <div class="servings"><div class="stepper"><button type="button" id="rvLess" aria-label="Fewer servings">−</button><b id="rvServes">${cur.servings}</b><button type="button" id="rvMore" aria-label="More servings">+</button></div><small>Serves${cur.servings !== r.serves ? " (quantities adjusted)" : ""}</small></div>
      <div><b>${esc(r.level)}</b><small>Difficulty</small></div>
    </div>
    ${notes.join("")}
    <h3>Ingredients</h3>
    <ul class="ings">${ings}</ul>
    ${scored ? `<p class="legend"><span><span class="mark have">✓</span>You have it</span><span><span class="mark pantry">✓</span>Kitchen basic</span><span><span class="mark need">+</span>Need to buy</span><span><span class="mark opt"></span>Optional</span></p>` : ""}
    <h3>Method</h3>
    <p class="hint">Tap a step when it's done.</p>
    <ol class="steps">${steps}</ol>
    ${extra.length ? `<div class="extra">${extra.join("")}</div>` : ""}
    <h3>My version</h3>
    <textarea id="rvNotes" rows="3" maxlength="2000" placeholder="Your notes, e.g. less chilli, add a little more coconut" aria-label="My notes">${esc(cur.notes)}</textarea>
    <div class="save-row"><span class="muted">Saves your servings, skipped items and notes for next time.</span><button type="button" class="btn-sm primary" id="rvSave">Save my version</button></div>
    ${r.ai ? `<p class="credit">Suggested by AI Chef (Google Gemini). Check quantities as you cook.</p>` : ""}
  </div>`;

  $("rvLess").onclick = () => { if (cur.servings > 1) { cur.servings--; keepScroll(renderRecipe); } };
  $("rvMore").onclick = () => { if (cur.servings < 50) { cur.servings++; keepScroll(renderRecipe); } };
  $("rvNotes").oninput = (e) => { cur.notes = e.target.value; };
  $("dlgBody").querySelectorAll("[data-skip]").forEach((b) => {
    b.onclick = () => {
      const name = r.ingredients[Number(b.dataset.skip)].name;
      if (cur.skipped.has(name)) cur.skipped.delete(name); else cur.skipped.add(name);
      keepScroll(renderRecipe);
    };
  });
  $("rvSave").onclick = async () => {
    try {
      await api("custom/save", { recipeId: r.id, snapshot: snap(r), servings: cur.servings, skipped: [...cur.skipped], notes: cur.notes });
      toast("Your version is saved.");
    } catch (err) { toast(err.message); }
  };
  $("rvFav").onclick = async () => {
    try {
      const res = await api("favourites/toggle", { recipeId: r.id, snapshot: snap(r) });
      cur.favourite = res.saved;
      toast(res.saved ? "Saved to favourites." : "Removed from favourites.");
      keepScroll(renderRecipe);
      if (state.view === "favs") loadFavourites();
    } catch (err) { toast(err.message); }
  };
  $("rvCooked").onclick = async () => {
    try {
      const res = await api("history/cooked", { recipeId: r.id, snapshot: snap(r) });
      cur.cooked = res.cookedCount;
      toast("Nice! Added to your history.");
      keepScroll(renderRecipe);
    } catch (err) { toast(err.message); }
  };
  $("rvShop").onclick = async () => {
    try {
      const res = await api("shopping/from-recipe", { recipeId: r.id, snapshot: snap(r), items: state.items, pantry: pantryOn(), skipped: [...cur.skipped] });
      toast(res.added ? `Added ${res.added} item${res.added === 1 ? "" : "s"} to your shopping list.` : "You already have everything for this.");
      setShopBadge(res.items);
    } catch (err) { toast(err.message); }
  };
  $("rvPlan").onclick = () => { cur.planOpen = !cur.planOpen; keepScroll(renderRecipe); };
  const add = $("rvPlanAdd");
  if (add) add.onclick = async () => {
    try {
      await api("plan/set", { recipeId: r.id, snapshot: snap(r), date: $("rvPlanDay").value, slot: $("rvPlanSlot").value });
      cur.planOpen = false;
      toast("Added to your meal plan.");
      keepScroll(renderRecipe);
      if (state.view === "plan") loadPlan();
    } catch (err) { toast(err.message); }
  };
}

function keepScroll(fn) {
  const top = $("dlg").scrollTop;
  fn();
  $("dlg").scrollTop = top;
}

function isoDate(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/* ---------------- Start ---------------- */

{
  refreshChecks();

  // login / sign up
  document.querySelectorAll(".tab").forEach((t) => { t.onclick = () => setAuthMode(t.dataset.mode); });
  $("authForm").onsubmit = submitAuth;

  // header
  $("subBtn").onclick = openCheckout;
  $("acctBtn").onclick = openAccount;

  // checkout
  $("payBtn").onclick = () => confirmPayment("success");
  $("failBtn").onclick = () => confirmPayment("failed");

  // items
  const input = $("ingInput");
  input.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === ",") && input.value.trim()) {
      e.preventDefault();
      addItems(input.value);
      input.value = "";
    } else if (e.key === "Enter") {
      e.preventDefault();
      findRecipes();
    } else if (e.key === "Backspace" && !input.value && state.items.length) {
      removeItem(state.items.length - 1);
    }
  });
  input.addEventListener("paste", (e) => {
    const text = e.clipboardData.getData("text");
    if (/[,\n;]/.test(text)) { e.preventDefault(); addItems(text); }
  });
  $("field").addEventListener("click", (e) => { if (!e.target.closest("button")) input.focus(); });
  $("chips").addEventListener("click", (e) => {
    const b = e.target.closest(".chip-x");
    if (b) { removeItem(Number(b.dataset.i)); input.focus(); }
  });
  $("findBtn").onclick = findRecipes;
  $("clearBtn").onclick = () => {
    state.items = [];
    state.searched = false;
    state.aiItems = [];
    state.checked = [];
    state.warnings = [];
    $("formMsg").textContent = "";
    refreshChecks();
    renderResults();
    input.focus();
  };
  $("pantryToggle").onchange = () => { if (state.searched) findRecipes(); };
  document.querySelectorAll(".nav-link").forEach((b) => { b.onclick = () => showView(b.dataset.view); });
  setupFeatures();
  document.querySelectorAll(".f-btn").forEach((b) => {
    b.onclick = () => {
      state.filter = b.dataset.filter;
      document.querySelectorAll(".f-btn").forEach((x) => x.classList.toggle("on", x === b));
      renderResults();
    };
  });

  // close buttons and click-outside for every dialog
  document.querySelectorAll("dialog").forEach((d) => {
    d.addEventListener("click", (e) => { if (e.target === d || e.target.closest("[data-close]")) d.close(); });
  });

  // who is this?
  fetch("/api/auth/me", { credentials: "same-origin" })
    .then(async (res) => {
      if (res.ok) return enterApp((await res.json()).user);
      if (res.status === 401) { showAuth(); return; }
      throw new Error();
    })
    .catch(() => {
      showAuth();
      $("authMsg").textContent = "Can't reach the server. Start it with npm run dev, or open the live site.";
    });
}
