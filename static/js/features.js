/* =====================================================================
   ADUKALA AI: MORE FEATURES
   My Kitchen (expiry), Meal Planner, Smart Shopping List, Favourites,
   Recipe History and Feedback. Uses api(), state, esc() from app.js.
   ===================================================================== */

/* ---------------- Switching pages ---------------- */

const LOADERS = {
  kitchen: () => loadKitchen(),
  plan: () => loadPlan(),
  shopping: () => loadShopping(),
  favs: () => loadFavourites(),
  history: () => loadHistory(),
};

function showView(name) {
  if (state.locked && name !== "cook") { toast("Subscribe to use this."); name = "cook"; }
  state.view = name;
  document.querySelectorAll(".view").forEach((v) => { v.hidden = v.id !== "view-" + name; });
  document.querySelectorAll(".nav-link").forEach((b) => b.classList.toggle("on", b.dataset.view === name));
  window.scrollTo(0, 0);
  if (LOADERS[name]) LOADERS[name]().catch((err) => { if (!err.locked) toast(err.message); });
}

function recipeCard(r, extra = "") {
  if (r.removed) return `<div class="card removed"><h4>This recipe was removed</h4><p class="muted">The admin took it off the list.</p></div>`;
  return card(r).replace("</button>", `${extra}</button>`);
}

function bindCards(root) {
  root.querySelectorAll(".card[data-i]").forEach((c) => { c.onclick = () => openRecipe(shown[Number(c.dataset.i)]); });
}

const daysText = (n) => n < 0 ? `Expired ${-n} day${n === -1 ? "" : "s"} ago` : n === 0 ? "Expires today" : n === 1 ? "Expires tomorrow" : `Expires in ${n} days`;

/* ---------------- My Kitchen and Expiry Management ---------------- */

async function loadKitchen() {
  const data = await api("kitchen");
  state.kitchen = data.items;
  const soon = data.expiringSoon;
  const badge = $("expBadge");
  badge.hidden = !soon.length;
  badge.textContent = soon.length;
  const note = $("expiryNote");
  note.hidden = !soon.length;
  note.innerHTML = soon.length
    ? `<b>Use soon:</b> ${soon.map((i) => `${esc(i.mg || i.text)} (${daysText(i.daysLeft).toLowerCase()})`).join(", ")}. Recipes that use them are shown first.`
    : "";
  if (state.view === "kitchen") renderKitchen();
}

function renderKitchen() {
  const list = $("kitchenList");
  if (!state.kitchen.length) {
    list.innerHTML = `<div class="empty"><b>Your kitchen list is empty.</b> Add what you have at home, or save your items from the Cook page.</div>`;
    return;
  }
  list.innerHTML = `<div class="table-wrap"><table class="tbl"><thead><tr><th>Item</th><th>Malayalam</th><th>Expiry date</th><th>Status</th><th></th></tr></thead><tbody>
    ${state.kitchen.map((k) => {
      const cls = k.daysLeft === null ? "" : k.daysLeft < 0 ? "expired" : k.daysLeft <= 3 ? "trial" : "active";
      const status = k.daysLeft === null ? `<span class="muted">No date</span>` : `<span class="pill ${cls}">${daysText(k.daysLeft)}</span>`;
      return `<tr><td><b>${esc(k.text)}</b></td><td lang="ml">${esc(k.ml)}</td>
        <td><input type="date" class="date-in" data-id="${k.id}" value="${esc(k.expiresOn || "")}" aria-label="Expiry date for ${esc(k.text)}"></td>
        <td>${status}</td><td><button type="button" class="mini" data-del="${k.id}">Remove</button></td></tr>`;
    }).join("")}</tbody></table></div>`;
  list.querySelectorAll(".date-in").forEach((inp) => {
    inp.onchange = async () => {
      await api("kitchen/update", { id: Number(inp.dataset.id), expiresOn: inp.value || null });
      loadKitchen();
    };
  });
  list.querySelectorAll("[data-del]").forEach((b) => {
    b.onclick = async () => { await api("kitchen/delete", { id: Number(b.dataset.del) }); loadKitchen(); };
  });
}

async function addToKitchen(items, expiresOn) {
  const res = await api("kitchen/add", { items, expiresOn: expiresOn || null });
  await loadKitchen();
  return res;
}

function useKitchen(search) {
  if (!state.kitchen.length) { toast("My Kitchen is empty. Add items there first."); return; }
  for (const k of state.kitchen) {
    if (!state.items.some((x) => x.toLowerCase() === k.text.toLowerCase())) state.items.push(k.text);
  }
  state.items = state.items.slice(0, 20);
  refreshChecks();
  if (search) { showView("cook"); findRecipes(); }
}

/* ---------------- Smart Shopping List ---------------- */

function setShopBadge(items) {
  const left = (items || []).filter((i) => !i.done).length;
  $("shopBadge").hidden = !left;
  $("shopBadge").textContent = left;
}

async function loadShoppingCount() {
  setShopBadge((await api("shopping")).items);
}

async function loadShopping() {
  renderShopping((await api("shopping")).items);
}

function renderShopping(items) {
  state.shopping = items;
  setShopBadge(items);
  const todo = items.filter((i) => !i.done);
  const done = items.filter((i) => i.done);
  const row = (i) => `<li class="shop-item${i.done ? " done" : ""}">
      <label><input type="checkbox" data-toggle="${i.id}" ${i.done ? "checked" : ""}>
        <span><b>${esc(i.name)}</b> ${i.ml ? `<span lang="ml" class="muted">${esc(i.ml)}</span>` : ""}
        ${i.qty ? `<span class="qty-tag">${esc(i.qty)}</span>` : ""}
        ${i.forRecipes ? `<small>For ${esc(i.forRecipes)}</small>` : ""}</span></label>
      <button type="button" class="chip-x" data-del="${i.id}" aria-label="Remove ${esc(i.name)}">×</button></li>`;
  $("shopList").innerHTML = !items.length
    ? `<div class="empty"><b>Nothing to buy.</b> Open a recipe and tap "Add missing to shopping list", or plan your week in the Meal Planner.</div>`
    : `<div class="shop-cols">
        <div><h3>To buy <span class="count">${todo.length}</span></h3><ul class="shop-list">${todo.map(row).join("") || `<li class="muted">All done.</li>`}</ul></div>
        <div><h3>Got it <span class="count">${done.length}</span></h3><ul class="shop-list">${done.map(row).join("") || `<li class="muted">Tick items as you buy them.</li>`}</ul>
        ${done.length ? `<p class="muted small">Clearing ticked items also adds them to My Kitchen.</p>` : ""}</div>
      </div>`;
  $("shopList").querySelectorAll("[data-toggle]").forEach((c) => {
    c.onchange = async () => renderShopping((await api("shopping/toggle", { id: Number(c.dataset.toggle) })).items);
  });
  $("shopList").querySelectorAll("[data-del]").forEach((b) => {
    b.onclick = async () => renderShopping((await api("shopping/delete", { id: Number(b.dataset.del) })).items);
  });
}

/* ---------------- Meal Planner ---------------- */

const SLOTS = [["breakfast", "Breakfast"], ["lunch", "Lunch"], ["dinner", "Dinner"]];
let planStart = null;
let planEntries = [];
let pickTarget = null;

async function loadPlan() {
  const data = await api("plan" + (planStart ? `?start=${planStart}` : ""));
  planStart = data.start;
  planEntries = data.entries;
  renderPlan();
}

function renderPlan() {
  const start = new Date(planStart + "T00:00:00");
  const days = Array.from({ length: 7 }, (_, k) => { const d = new Date(start); d.setDate(d.getDate() + k); return d; });
  const end = days[6];
  $("planRange").textContent = `${start.toLocaleDateString("en-IN", { day: "numeric", month: "short" })} to ${end.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}`;
  const today = isoDate(new Date());
  shown = [];
  const cell = (day, slot) => {
    const e = planEntries.find((x) => x.date === day && x.slot === slot);
    if (!e) return `<td><button type="button" class="plan-add" data-day="${day}" data-slot="${slot}">+ Add</button></td>`;
    if (e.recipe.removed) return `<td><span class="muted">Removed recipe</span> <button type="button" class="chip-x" data-clear="${day}|${slot}" aria-label="Clear">×</button></td>`;
    const idx = shown.push(e.recipe) - 1;
    return `<td><div class="plan-dish"><button type="button" class="plan-open" data-i="${idx}"><b>${esc(e.recipe.name)}</b>${e.recipe.ml ? `<small lang="ml">${esc(e.recipe.ml)}</small>` : ""}</button>
      <button type="button" class="chip-x" data-clear="${day}|${slot}" aria-label="Remove ${esc(e.recipe.name)}">×</button></div></td>`;
  };
  $("planGrid").innerHTML = `<thead><tr><th>Day</th>${SLOTS.map(([, l]) => `<th>${l}</th>`).join("")}</tr></thead><tbody>
    ${days.map((d) => { const iso = isoDate(d); return `<tr class="${iso === today ? "today" : ""}"><th scope="row">${d.toLocaleDateString("en-IN", { weekday: "short" })}<small>${d.toLocaleDateString("en-IN", { day: "numeric", month: "short" })}</small></th>
      ${SLOTS.map(([s]) => cell(iso, s)).join("")}</tr>`; }).join("")}</tbody>`;
  $("planGrid").querySelectorAll(".plan-open").forEach((b) => { b.onclick = () => openRecipe(shown[Number(b.dataset.i)]); });
  $("planGrid").querySelectorAll("[data-clear]").forEach((b) => {
    b.onclick = async () => { const [date, slot] = b.dataset.clear.split("|"); await api("plan/clear", { date, slot }); loadPlan(); };
  });
  $("planGrid").querySelectorAll(".plan-add").forEach((b) => { b.onclick = () => openPicker(b.dataset.day, b.dataset.slot); });
}

function movePlan(days) {
  const d = new Date(planStart + "T00:00:00");
  d.setDate(d.getDate() + days);
  planStart = isoDate(d);
  loadPlan();
}

async function openPicker(day, slot) {
  pickTarget = { day, slot };
  const d = new Date(day + "T00:00:00");
  $("pickFor").textContent = `${SLOTS.find(([s]) => s === slot)[1]} on ${d.toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "short" })}`;
  $("pickSearch").value = "";
  let favs = [];
  try { favs = (await api("favourites")).recipes.filter((r) => !r.removed); } catch { /* ignore */ }
  pickList.all = [...favs.map((r) => ({ ...r, fav: true })), ...state.recipes.filter((r) => !favs.some((f) => f.id === r.id))];
  pickList();
  $("pickDlg").showModal();
  $("pickSearch").focus();
}

function pickList() {
  const q = $("pickSearch").value.trim().toLowerCase();
  const list = (pickList.all || []).filter((r) => !q || r.name.toLowerCase().includes(q) || (r.ml || "").includes(q));
  $("pickList").innerHTML = list.slice(0, 60).map((r, k) => `<button type="button" class="pick-item" data-k="${k}">
      <i class="vm ${r.veg ? "veg" : "nonveg"}"></i><span><b>${esc(r.name)}</b>${r.ml ? ` <span lang="ml" class="muted">${esc(r.ml)}</span>` : ""}</span>
      ${r.fav ? `<span class="pill">Favourite</span>` : `<span class="muted small">${r.time.total} min</span>`}</button>`).join("") || `<p class="muted">No recipes match.</p>`;
  $("pickList").querySelectorAll(".pick-item").forEach((b) => {
    b.onclick = async () => {
      const r = list[Number(b.dataset.k)];
      try {
        await api("plan/set", { recipeId: r.id, snapshot: r.ai ? r : undefined, date: pickTarget.day, slot: pickTarget.slot });
        $("pickDlg").close();
        loadPlan();
      } catch (err) { toast(err.message); }
    };
  });
}

/* ---------------- Favourites and History ---------------- */

async function loadFavourites() {
  const { recipes } = await api("favourites");
  shown = [];
  $("favList").innerHTML = recipes.length
    ? `<div class="grid">${recipes.map((r) => recipeCard(r)).join("")}</div>`
    : `<div class="empty"><b>No favourites yet.</b> Open a recipe and tap "Save to favourites".</div>`;
  bindCards($("favList"));
}

async function loadHistory() {
  const { history } = await api("history");
  shown = [];
  const when = (d) => {
    const mins = Math.round((Date.now() - new Date(d).getTime()) / 60000);
    if (mins < 60) return mins <= 1 ? "just now" : `${mins} min ago`;
    if (mins < 1440) return `${Math.round(mins / 60)} h ago`;
    return fmtDate(d);
  };
  $("histList").innerHTML = history.length
    ? `<div class="table-wrap"><table class="tbl"><thead><tr><th>Recipe</th><th>Last opened</th><th>Cooked</th><th></th></tr></thead><tbody>
      ${history.map((h) => {
        if (h.recipe.removed) return `<tr><td class="muted">Removed recipe</td><td>${when(h.viewedAt)}</td><td>${h.cookedCount || "–"}</td><td></td></tr>`;
        const idx = shown.push(h.recipe) - 1;
        return `<tr><td><b>${esc(h.recipe.name)}</b> ${h.recipe.ml ? `<span lang="ml" class="muted">${esc(h.recipe.ml)}</span>` : ""}${h.recipe.ai ? ` <span class="pill">AI Chef</span>` : ""}</td>
          <td>${when(h.viewedAt)}</td><td>${h.cookedCount ? `${h.cookedCount} time${h.cookedCount === 1 ? "" : "s"}, last ${fmtDate(h.lastCookedAt)}` : "–"}</td>
          <td><button type="button" class="mini" data-i="${idx}">Open</button></td></tr>`;
      }).join("")}</tbody></table></div>`
    : `<div class="empty"><b>No history yet.</b> Recipes you open show up here.</div>`;
  $("histList").querySelectorAll("button[data-i]").forEach((b) => { b.onclick = () => openRecipe(shown[Number(b.dataset.i)]); });
}

/* ---------------- Feedback ---------------- */

async function loadMyFeedback() {
  const box = $("fbList");
  if (!box) return;
  try {
    const { feedback } = await api("feedback");
    box.innerHTML = feedback.length ? `<ul class="fb-mine">${feedback.map((f) => `<li>
        <div class="fb-top"><span>${"★".repeat(f.rating)}${"☆".repeat(5 - f.rating)}</span><span class="pill ${f.status === "resolved" ? "success" : f.status === "in_progress" ? "trial" : ""}">${{ new: "Sent", in_progress: "Being looked at", resolved: "Resolved" }[f.status]}</span><span class="muted small">${fmtDate(f.createdAt)}</span></div>
        <p>${esc(f.message)}</p>${f.reply ? `<p class="fb-reply"><b>Reply from Adukala AI:</b> ${esc(f.reply)}</p>` : ""}</li>`).join("")}</ul>` : "";
  } catch { box.innerHTML = ""; }
}

/* ---------------- Wiring ---------------- */

function setupFeatures() {
  $("useKitchenBtn").onclick = () => useKitchen(false);
  $("saveKitchenBtn").onclick = async () => {
    const res = await addToKitchen(state.items);
    toast(res.added ? `Saved ${res.added} item${res.added === 1 ? "" : "s"} to My Kitchen.` : "Those are already in My Kitchen.");
  };
  $("cookKitchenBtn").onclick = () => useKitchen(true);
  $("kitchenForm").onsubmit = async (e) => {
    e.preventDefault();
    const text = $("kitchenItem").value.trim();
    if (!text) return;
    $("kitchenMsg").textContent = "";
    try {
      const res = await addToKitchen([text], $("kitchenDate").value);
      if (res.skipped.length) $("kitchenMsg").textContent = `"${res.skipped.join(", ")}" isn't a kitchen item we know. Check the spelling.`;
      else { $("kitchenItem").value = ""; $("kitchenDate").value = ""; $("kitchenItem").focus(); }
    } catch (err) { $("kitchenMsg").textContent = err.message; }
  };

  $("shopForm").onsubmit = async (e) => {
    e.preventDefault();
    const name = $("shopItem").value.trim();
    if (!name) return;
    $("shopMsg").textContent = "";
    try {
      renderShopping((await api("shopping/add", { name })).items);
      $("shopItem").value = "";
    } catch (err) { $("shopMsg").textContent = err.message; }
  };
  $("clearShopBtn").onclick = async () => {
    const res = await api("shopping/clear-done", {});
    renderShopping(res.items);
    if (res.movedToKitchen) { toast(`Moved ${res.movedToKitchen} bought item${res.movedToKitchen === 1 ? "" : "s"} to My Kitchen.`); loadKitchen(); }
  };
  $("copyShopBtn").onclick = async () => {
    const todo = (state.shopping || []).filter((i) => !i.done);
    const text = "Shopping list (Adukala AI)\n" + todo.map((i) => `- ${i.name}${i.ml ? " (" + i.ml + ")" : ""}${i.qty ? ": " + i.qty : ""}`).join("\n");
    try { await navigator.clipboard.writeText(text); toast("List copied. Paste it in WhatsApp."); } catch { toast("Couldn't copy here."); }
  };

  $("planPrev").onclick = () => movePlan(-7);
  $("planNext").onclick = () => movePlan(7);
  $("planToday").onclick = () => { planStart = null; loadPlan(); };
  $("planShopBtn").onclick = async () => {
    const res = await api("plan/shopping", { start: planStart });
    toast(res.added ? `Added ${res.added} item${res.added === 1 ? "" : "s"} to your shopping list.` : "Nothing missing. You have everything for this week.");
    loadShoppingCount();
  };
  $("pickSearch").oninput = pickList;
}
