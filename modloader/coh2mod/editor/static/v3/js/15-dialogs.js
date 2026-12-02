"use strict";
/* ===================== POPOVERS, TOASTS, DIALOGS ===================== */
function toast(kind, title, msg) {
  const el = document.createElement("div");
  el.className = "toast " + kind;
  el.innerHTML = `${ic(kind === "err" ? "i-alert" : kind === "info" ? "i-info" : "i-check", `color:var(--${kind === "err" ? "danger" : kind === "info" ? "brass-2" : "ok"});margin-top:2px`)}<div style="flex:1;min-width:0;overflow-wrap:anywhere"><b>${esc(title)}</b><p>${esc(msg || "")}</p></div><button class="row-btn" style="width:22px;height:22px">${ic("i-x", "width:14px")}</button>`;
  el.querySelector(".row-btn").onclick = () => el.remove();
  $("#toasts").prepend(el);
  setTimeout(() => el.remove(), kind === "err" ? 12000 : 6000);
}
function popover(anchor, html, up) {
  closePop();
  const p = document.createElement("div");
  p.className = "pop"; p.id = "pop"; p.innerHTML = html;
  document.body.appendChild(p);
  const r = anchor.getBoundingClientRect();
  p.style.left = Math.max(8, Math.min(r.left, innerWidth - p.offsetWidth - 8)) + "px";
  p.style.top = (up ? r.top - p.offsetHeight - 6 : r.bottom + 6) + "px";
  setTimeout(() => document.addEventListener("click", outside), 0);
  return p;
}
function closePop() { const p = $("#pop"); if (p) p.remove(); document.removeEventListener("click", outside); }
function outside(e) { if (!e.target.closest("#pop")) closePop(); }
function dlg(id, html) {
  const d = $("#" + id);
  d.innerHTML = html;
  if (!d.open) d.showModal();
  d.querySelectorAll("[data-close]").forEach((b) => { b.onclick = () => d.close(); });
  return d;
}
const dlgHead = (t, p) => `<div class="dlg-h"><div><div class="h2">${t}</div>${p ? `<p>${p}</p>` : ""}</div><span class="grow"></span><button class="btn ghost icon" data-close>${ic("i-x")}</button></div>`;
/* Yes/no in a dialog. Esc fires only "cancel" in the Claude browser pane, so cancel and close both answer no. */
function ask(title, msg, ok, warn) {
  return new Promise((res) => {
    let done = false;
    const fin = (v) => { if (!done) { done = true; res(v); } };
    const d = dlg("d-confirm", `<div class="dlg">${dlgHead(title)}<div class="dlg-b">${warn ? `<div class="banner warn" style="margin:0">${ic("i-alert")}<p>${msg}</p></div>` : `<p style="margin:0">${msg}</p>`}</div><div class="dlg-f"><span class="grow"></span><button class="btn" data-close>Cancel</button><button class="btn ${warn ? "" : "primary"}" id="cf-ok">${ok}</button></div></div>`);
    $("#cf-ok").onclick = () => { fin(true); d.close(); };
    d.addEventListener("close", () => fin(false), { once: true });
    d.addEventListener("cancel", () => fin(false), { once: true });
  });
}

async function projectMenu() {
  let p;
  try { p = await api("projects"); } catch (e) { toast("err", "No project list", msgText(e)); return; }
  const pop = popover($("#projbtn"), `<div class="lbl">Projects beside this one</div>
    ${p.list.length ? "" : `<div class="mi muted" style="cursor:default">No readable mod.toml beside this project</div>`}
    ${p.list.map((x, i) => `<button class="mi" data-pi="${i}" ${x.open ? "disabled" : ""}>${ic("i-folder")}<span style="min-width:0"><b>${esc(x.id)}</b><small class="mono" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:320px">${esc(x.dir)}${x.open ? " · open now" : ""}</small></span>${x.open ? ic("i-check", "margin-left:auto;color:var(--brass-2)") : ""}</button>`).join("")}
    <hr><button class="mi" data-p="open">${ic("i-folder")}Open a project folder...</button><button class="mi" data-p="new">${ic("i-plus")}Start a new project...</button>
    <hr><button class="mi" data-p="quit">${ic("i-door")}Quit the editor</button>`);
  pop.onclick = (e) => {
    const b = e.target.closest("[data-pi],[data-p]");
    if (!b || b.disabled) return;
    closePop();
    if (b.dataset.pi !== undefined) switchProject("project", { dir: p.list[+b.dataset.pi].dir });
    else if (b.dataset.p === "quit") quit();
    else projectsDlg(p, b.dataset.p);
  };
}
function projectsDlg(p, focus) {
  const d = dlg("d-projects", `<div class="dlg">${dlgHead("Projects", "A project is one mod: a folder with mod.toml, your unit files and art.")}<div class="dlg-b">
    <div class="field"><span>Open a project folder</span><div class="inline"><input class="input mono" id="pj-dir" placeholder="paste a project folder, like C:\\Mods\\my_mod"><button class="btn" id="pj-open">Open</button></div></div>
    <div class="field"><span>Start a new project</span><div class="inline"><input class="input mono" id="pj-id" placeholder="mod id, like my_mod"><button class="btn" id="pj-new">Create</button></div><small id="pj-where">Letters, digits, _ and -. Made in ${esc(p.folder)}.</small></div>
    <p class="why" id="pj-msg" style="color:var(--danger);margin:0"></p></div></div>`);
  const dir = () => p.folder.replace(/[\\/]+$/, "") + "\\" + $("#pj-id").value.trim();
  $("#pj-id").oninput = () => { $("#pj-where").textContent = $("#pj-id").value.trim() ? "The new project goes into " + dir() : "Letters, digits, _ and -. Made in " + p.folder + "."; };
  const go = (name, body) => switchProject(name, body).then((ok) => { if (ok) d.close(); }, (e) => { $("#pj-msg").textContent = msgText(e); });
  $("#pj-open").onclick = () => go("project", { dir: $("#pj-dir").value.trim() });
  $("#pj-new").onclick = () => { if (!$("#pj-id").value.trim()) { $("#pj-msg").textContent = "Give the new project a mod id first."; return; } go("new_project", { dir: dir(), id: $("#pj-id").value.trim() }); };
  setTimeout(() => { const n = $(focus === "new" ? "#pj-id" : "#pj-dir"); if (n) n.focus(); }, 30);
}
async function switchProject(name, body) {
  if (!body.dir) throw Object.assign(new Error("dir"), { messages: [{ type: "error", msg: "Give a project folder (the full path)." }] });
  if (!(await dropEdits())) return false;
  await api(name, null, body);
  S.u = null; S.draft = null; S.edits = {}; S.view = "home"; S.ov = null; S.slotCache = {}; S.runs = [];
  Object.assign(S.cp, { keys: [], data: null, err: null, q: "", bal: null, berr: null });
  Object.assign(S.hs, { data: null, err: null, open: "", files: null, name: "" });
  Object.assign(S.up, { sel: "", page: null, ed: {}, nu: null });          // never carry edits into another mod
  Object.assign(S.ab, { sel: "", page: null, ed: {}, nu: null, list: null });
  Object.assign(S.cm, { sel: "", page: null, ed: {}, nu: null, pick: null });
  Object.assign(S.pk, { data: null, whole: true, picked: {}, id: "", version: "", path: "", done: null, prev: null, perr: null, how: {}, names: {} });
  await loadState();
  await refreshLists();
  toast("ok", "Opened " + (S.st.mod_id), (S.st.project));
  return true;
}
async function quit() {
  if (S.saving || S.busy) return;
  if (!(await ask("Quit the editor?", "The editor stops. " + (nDirty() ? "Your unsaved changes are lost. " : "") + "Start it again with Mod Editor.bat.", "Quit"))) return;
  try { await api("bye", null, {}); } catch (e) { /* already gone */ }
  S.edits = {};
  toast("info", "Editor stopped", "You can close this tab.");
}
function settingsDlg() {
  const s = S.settings;
  const okl = (x) => x.ok ? `<span class="okline ok">${ic("i-check", "width:14px")}${esc(x.exe)} found</span>` : `<span class="okline" style="color:var(--danger)">${ic("i-alert", "width:14px")}${x.dir ? "no " + esc(x.exe) + " in this folder" : "not set"}</span>`;
  const d = dlg("d-settings", `<div class="dlg">${dlgHead("Settings", "Folders the editor uses. Test in game starts your private server and BattleServer, then the game.")}<div class="dlg-b">
    ${!s ? `<p class="muted">Could not read the settings.</p>` : `
    <div class="field"><span>Company of Heroes 2</span><input class="input mono" value="${esc(s.game)}" readonly><small>Set when the editor starts; changes need an editor restart.</small></div>
    <div class="field"><span>Private server (ageLANServer)</span><input class="input mono" id="set-server" value="${esc(s.server.dir)}" placeholder="like C:\\ageLANServer">${okl(s.server)}<small>The folder with server.exe.</small></div>
    <div class="field"><span>BattleServer</span><input class="input mono" id="set-bs" value="${esc(s.battleserver.dir)}" placeholder="like C:\\BattleServer">${okl(s.battleserver)}<small>The folder with BattleServer.exe.</small></div>
    <small class="muted">Stored in <span class="mono">${esc(s.ini)}</span>; the Blender add-on uses the same file when its own folder fields are empty.</small>`}
    <p class="why" id="set-msg" style="color:var(--danger);margin:0"></p></div>
    <div class="dlg-f"><span class="grow"></span><button class="btn" data-close>Cancel</button><button class="btn primary" id="set-save" ${s ? "" : "disabled"}>Save</button></div></div>`);
  const sv = $("#set-save");
  if (sv) sv.onclick = async () => {
    try {
      S.settings = await api("settings", null, { server: $("#set-server").value, battleserver: $("#set-bs").value });
    } catch (e) { $("#set-msg").textContent = msgText(e); return; }
    d.close();
    renderStatus();
    if (S.view === "unit") renderMain();
    toast("ok", "Settings saved", "Test in game can start the servers now.");
  };
}
function helpDlg() {
  dlg("d-help", `<div class="dlg">${dlgHead("How the editor works")}<div class="dlg-b"><ol class="how">
    <li><b>Make a new unit</b>: pick a game unit as the base in the library, then name it and pick its build-menu cell.</li>
    <li><b>Follow the steps</b> on the left of a new unit: stats, weapons, model (optional), test in game. The green button at the bottom always says what is next.</li>
    <li><b>Finished units</b> (after their first Test in game from step 6) open in a compact overview instead: click Edit on a block, change numbers, Save, Test in game. "Walk through the steps again" brings the steps back.</li>
    <li><b>Mod overview</b> lists all your units side by side; click a column to sort and compare.</li>
    <li><b>Save</b> with that button or Ctrl+S. Changes go into the unit files of your project.</li>
    <li><b>Test in game</b> builds the mod and starts the game. Close the game and WorldBuilder first.</li></ol>
    <p class="muted" style="margin:0">The bar at the top shows the whole tool chain: Blender makes models, the editor sets stats, the engine builds, the launcher shares. Keys: Ctrl+S save, Ctrl+Enter test in game, / search the library, Esc close.</p>
    <p class="muted" style="margin:0">The old editor page is still there for now: project menu, Old editor page.</p></div></div>`);
}

/* ---------- sound / effect browser ---------- */
const br = { slot: null, folder: "", seq: 0, audio: null, timer: null };
function soundDlg(i) {
  const g = curW(), s = S.u.sl[g.weapon], slot = s.slots[i];
  br.slot = slot; br.folder = "";
  const d = dlg("d-sound", `<div class="dlg">${dlgHead("Change " + esc(slot.label), esc(wTitle(g)) + " &middot; now: " + esc(slot.own_wav ? wavText(slot.pick) : bare(slot.pick || slot.stock)))}<div class="dlg-b">
    <div class="search">${ic("i-search")}<input class="input" id="br-q" placeholder="search, e.g. katyusha fire" style="width:100%"></div>
    <div id="br-crumbs" class="lib-row"></div><p class="why" id="br-msg" style="color:var(--danger);margin:0"></p>
    <div class="browser-rows" id="br-rows"></div><small class="muted" id="br-more"></small>
    ${slot.kind === "sound" ? `<div class="field"><span>Or your own WAVs</span><small>From the project's sounds folder. Tick several: the game plays one of them at random per shot.</small>
      <div class="browser-rows" id="br-wavs"><div class="brow muted">Reading...</div></div>
      <div class="inline"><button class="btn sm ghost" id="br-wav-folder" title="Put your WAV files in this folder, then Read again">${ic("i-folder")}Open sounds folder</button><button class="btn sm ghost" id="br-wav-reread">${ic("i-reset")}Read again</button><span class="grow"></span><button class="btn sm" id="br-wavs-use">Use ticked WAVs</button></div></div>` : ""}</div></div>`);
  const stop = () => { if (br.audio) br.audio.pause(); };
  d.addEventListener("close", stop, { once: true });
  d.addEventListener("cancel", stop, { once: true });
  $("#br-q").oninput = () => { clearTimeout(br.timer); br.timer = setTimeout(() => loadBrowse().catch(() => {}), 250); };
  if (slot.kind === "sound") {
    $("#br-wav-folder").onclick = () => api("open_folder", null, { path: "sounds" }).catch(fail("Could not open the folder"));
    $("#br-wav-reread").onclick = () => loadWavs(slot).catch(() => {});
    $("#br-wavs-use").onclick = () => { const v = [...document.querySelectorAll("#br-wavs input:checked")].map((x) => x.value); if (!v.length) { $("#br-msg").textContent = "Tick at least one WAV."; return; } brPick(v); };
    loadWavs(slot).catch(() => {});
  }
  setTimeout(() => $("#br-q") && $("#br-q").focus(), 30);
  loadBrowse().catch((e) => { $("#br-msg").textContent = msgText(e); });
}
async function loadBrowse() {
  const seq = ++br.seq, sound = br.slot.kind === "sound";
  const r = await api("browse", { kind: sound ? "sound" : "fx", q: $("#br-q").value, folder: br.folder });
  if (seq !== br.seq || !$("#br-rows")) return;
  const parts = br.folder ? br.folder.split("\\") : [];
  $("#br-crumbs").innerHTML = [`<button class="chip" data-brf="">${sound ? "All sounds" : "All effects"}</button>`, ...parts.map((p, i) => `<button class="chip" data-brf="${esc(parts.slice(0, i + 1).join("\\"))}">${esc(p)}</button>`),
    ...r.folders.map((f) => `<button class="chip" data-brf="${esc(br.folder ? br.folder + "\\" + f : f)}" style="color:var(--muted)">${ic("i-folder", "width:13px")}${esc(f)}</button>`)].join("");
  $("#br-rows").innerHTML = r.rows.map((x) => `<div class="brow">${sound ? `<button class="btn sm ghost icon" data-brplay="${esc(x.path)}" title="Listen">${ic("i-play", "fill:currentColor;stroke:none;width:12px")}</button>` : ic("i-spark")}<span class="mono" title="${esc(x.path)}">${esc(x.path)}<small class="muted" style="display:block;font-family:var(--font)">${esc([sound ? x.waves + " waves" : "", x.used_by.length ? "used by " + x.used_by.join(", ") : ""].filter(Boolean).join(" · "))}</small></span><button class="btn sm" data-brpick="${esc(x.path)}">Use</button></div>`).join("") || `<div class="brow muted">Nothing matches.</div>`;
  $("#br-more").textContent = r.rows.length >= 200 ? "First 200 shown: narrow the search." : "";
}
async function loadWavs(slot) {
  const wavs = await api("wavs", {});
  if (br.slot !== slot || !$("#br-wavs")) return;
  const now = (Array.isArray(slot.pick) ? slot.pick : slot.own_wav ? [slot.pick] : []).map((p) => String(p).replace(/\\/g, "/").toLowerCase());
  $("#br-wavs").innerHTML = wavs.map((w) => `<label class="brow"><input type="checkbox" value="${esc(w)}" ${now.some((p) => p.endsWith("/" + w.toLowerCase()) || p === w.toLowerCase()) ? "checked" : ""}><span class="mono">${esc(w)}</span></label>`).join("")
    || `<div class="brow muted">No WAVs in the project's sounds folder yet.</div>`;
}
function playSound(path) {
  $("#br-msg").textContent = "";
  if (br.audio) br.audio.pause();
  br.audio = new Audio("/api/sound?path=" + encodeURIComponent(path));
  br.audio.play().catch(() => { const m = $("#br-msg"); if (m) m.textContent = "Cannot play this one."; else toast("err", "Cannot play this sound", ""); });
}
async function brPick(value) {
  if (!value || (Array.isArray(value) && !value.length)) { $("#br-msg").textContent = "Pick something first."; return; }
  const extra = { slot: br.slot.key, value };
  if (br.slot.effect) {
    if (!(await ask("Drop the repaint link?", "This drops your own effect " + esc(br.slot.effect.key) + ". The PNGs stay.", "Go on"))) return;
    extra.drop_effect = true;
  }
  try {
    await slWrite("pick", extra);
  } catch (e) { const m = $("#br-msg"); if (m) m.textContent = msgText(e); return; }
  $("#d-sound").close();
}

/* One sound & look write: saved at once. The unit file changed, so the unit and its weapons are read again. */
async function slWrite(route, extra) {
  const key = S.u.key, g = curW(), name = g.weapon;
  const fresh = await api(route, null, { key, weapon: name, etags: S.etags, ...extra });
  if (!S.u || S.u.key !== key) return;
  await reloadUnit();
  S.u.sl[name] = fresh;
  mergeEtags(fresh.etags);
  renderAll();
  toast("ok", "Saved sound & look", (pretty(name)) + ". Test in game builds it in.");
}
const slTry = (route, extra) => slWrite(route, extra).catch(fail("Not saved"));
async function makeWeaponCopy() {
  const key = S.u.key, g = curW();
  if (nDirty((p) => p === "w:" + g.weapon)) { toast("info", "Save first", "Save or discard this weapon's stat edits first."); return; }
  try {
    await api("save_weapon", null, { key, weapon: g.weapon, changes: {}, etags: S.etags, make_copy: true });
  } catch (e) { toast("err", "No copy made", msgText(e)); return; }
  await reloadUnit();
  renderAll();
  refreshLists();
  toast("ok", "Own copy made", "Pick its sounds and look. Other units keep the game weapon.");
}
async function weaponToStock() {
  const g = curW();
  const chain = g.items && g.items.length ? " and this unit's item/upgrade copies for it" : "";
  const s = S.u.sl[g.weapon], picks = s && !s.error && s.gun ? " Its sound and effect picks and gun model stay: they belong to the soldier's gun. To drop them too, use All back to game under Sound &amp; look first." : "";
  if (!(await ask("Back to the game weapon?", "Removes " + esc(g.copy) + esc(chain) + " with its stat changes, and uses the game's " + esc(wTitle(g)) + " again." + picks, "Use the game weapon", true))) return;
  delete S.edits["w:" + g.weapon];
  try {
    await api("weapon_to_stock", null, { key: S.u.key, weapon: g.weapon, etags: S.etags });
  } catch (e) { toast("err", "Not changed", msgText(e)); return; }
  await reloadUnit();
  renderAll();
  refreshLists();
  toast("ok", "Back to the game weapon", (wTitle(g)));
}
async function changeLook(v) {
  const g = curW(), s = S.u.sl[g.weapon];
  const o = s.look_options.find((x) => x.weapon === v);
  let drop = false;
  if (s.gun && !(o ? o.same_gun : s.stock_same_gun)) {
    if (!(await ask("Change the look?", "Your sound/effect picks and gun model belong to the old gun and will be removed.", "Go on", true))) { renderMain(); return; }
    drop = true;
  }
  await slTry("save_look", { look: v || null, drop_gun: drop });
}

/* ---------- add a building a squad builds (unit-built buildings spec 6) ---------- */
const BB = { squad: null, menu: "", cell: null, name: "", key: "", keyEdited: false, building: "", cells: null, list: null, pages: null, np: null };
// own pages (gate G-C passed 2026-10-26): any own page can go on any builder; the build adds it to the builder
const bbOwn = (m) => ((BB.pages && BB.pages.own) || []).some((p) => p.key === m);
const bbMenuArg = (b) => (b.menus.length > 1 || bbOwn(BB.menu) ? BB.menu : "");
async function bbOpen(squad) {
  const b = builderOf(squad);
  if (!b) return;
  Object.assign(BB, { squad: b.squad, menu: b.menus[0] || "", cell: null, name: "", key: "", keyEdited: false, building: "", cells: null, list: null, pages: null, np: null });
  bbDlg();
  try {
    BB.list = await api("built_buildings", { faction: b.faction });
    BB.building = BB.list.length ? BB.list[0].building : "";
  } catch (e) { BB.list = []; toast("err", "No building list", msgText(e)); }
  try { BB.pages = await api("pages", { unit: b.squad }); } catch (e) { BB.pages = { own: [], taken: [] }; }
  await bbCells();
}
async function bbCells() {
  const b = builderOf(BB.squad);
  BB.cells = null; BB.cell = null;
  if ($("#d-bb").open) bbDlg();
  try { BB.cells = await api("cells", { unit: b.squad, menu: bbMenuArg(b) }); } catch (e) { BB.cells = { error: msgText(e) }; }
  if ($("#d-bb").open) bbDlg();
}
function bbPageForm(b) {
  const np = BB.np;
  const taken = Object.fromEntries(((BB.pages && BB.pages.taken) || []).map((t) => [t.cell, t.page]));
  const cells = [11, 12, 13, 14, 21, 22, 23, 24, 31, 32, 33, 34];
  const ok = /^[a-z0-9_]+$/.test(np.key) && np.cell !== null;
  return `<div class="callout" style="display:flex;flex-direction:column;gap:8px">
    <b>New build page</b><span class="muted" style="font-weight:400">A page gets its own button on the builder's card. Pick where that button sits.</span>
    <div class="grid2"><div class="field"><span>Page name</span><input class="input" id="np-name" placeholder="like Special builds" value="${esc(np.name)}"></div>
      <div class="field"><span>Looks like</span><select class="select" id="np-copy">${b.menus.map((m) => `<option value="${esc(m)}" ${np.copy === m ? "selected" : ""}>${esc(m)} page</option>`).join("")}</select></div></div>
    <div class="field"><span>Page button (row, column)</span><div class="menu-grid" style="grid-template-columns:repeat(4,minmax(0,1fr))">${cells.map((c) => { const t = taken[c];
      return `<button class="cell ${t ? "taken" : "free"} ${np.cell === c ? "on" : ""}" ${t ? "disabled" : ""} data-npc="${c}" title="${t ? "Taken: " + esc(t) + " page" : "Free"}"><span class="no">r${String(c)[0]} c${String(c)[1]}</span><span>${t ? esc(pretty(t)) + " page" : np.cell === c ? esc(np.name || "New page") : "Free"}</span></button>`; }).join("")}</div></div>
    <p class="why" id="np-msg" style="color:var(--danger);margin:0"></p>
    <div style="display:flex;gap:8px"><button class="btn" id="np-cancel">Cancel</button><span class="grow"></span><button class="btn primary" id="np-ok" ${ok ? "" : "disabled"}>Make the page</button></div></div>`;
}
function bbDlg() {
  const b = builderOf(BB.squad);
  const ok = BB.building && /^[a-z0-9_-]+$/.test(BB.key) && BB.cell !== null;
  const grid = !BB.cells ? `<p class="muted">${ic("i-spin")} Reading the menu...</p>` : BB.cells.error ? `<p class="muted">${esc(BB.cells.error)}</p>`
    : `<div class="menu-grid" style="grid-template-columns:repeat(4,minmax(0,1fr))">${BB.cells.map((c) => { const t = c.mine || c.stock;
      return `<button class="cell ${c.mine ? "mine" : c.stock ? "taken" : "free"} ${BB.cell === c.cell ? "on" : ""}" ${t ? "disabled" : ""} data-bbc="${c.cell}" title="${t ? "Taken: " + esc(t) : "Free"}"><span class="no">r${String(c.cell)[0]} c${String(c.cell)[1]}</span><span>${t ? esc(pretty(t)) : BB.cell === c.cell ? esc(BB.name || "New") : "Free"}</span></button>`; }).join("")}</div>`;
  const d = dlg("d-bb", `<div class="dlg">${dlgHead("Add a building " + esc(b.name || pretty(b.squad)) + " build", "Your own copy of a game building gets a button in their build menu. The game building and its button stay as they are.")}<div class="dlg-b">
    <div class="grid2"><div class="field"><span>Copy of</span><select class="select" id="bb-building">${(BB.list || []).map((x) => `<option value="${esc(x.building)}" ${x.building === BB.building ? "selected" : ""}>${esc((x.name || pretty(x.building)) + " (" + x.building + ")")}</option>`).join("") || `<option>${BB.list ? "none" : "reading..."}</option>`}</select></div>
      <div class="field"><span>Build page</span><div class="subtabs" style="align-self:flex-start;flex-wrap:wrap">${b.menus.map((m) => `<button class="${BB.menu === m ? "on" : ""}" data-bbm="${esc(m)}">${esc(m)}</button>`).join("")}${((BB.pages && BB.pages.own) || []).map((p) => `<button class="${BB.menu === p.key ? "on" : ""}" data-bbm="${esc(p.key)}" title="Your page${p.on ? "" : " (new on this builder)"}">${esc(p.name || p.key)}</button>`).join("")}<button data-bbnp title="Make your own build page">+ New page</button></div></div>
      <div class="field"><span>In-game name</span><input class="input" id="bb-name" placeholder="like Heavy Bunker" value="${esc(BB.name)}"></div>
      <div class="field"><span>Building key</span><input class="input mono" id="bb-key" placeholder="made from the name" value="${esc(BB.key)}"><small>a-z, 0-9, _ and -</small></div></div>
    ${BB.np ? bbPageForm(b) : `<div class="field"><span>Free button (row, column)</span>${grid}</div>`}<p class="why" id="bb-msg" style="color:var(--danger);margin:0"></p></div>
    <div class="dlg-f"><button class="btn" data-close>Cancel</button><span class="grow"></span><span class="why">${ok ? "" : "Name or key and a free button"}</span><button class="btn primary" id="bb-ok" ${ok ? "" : "disabled"}>Create the building</button></div></div>`);
  d.querySelectorAll("[data-bbm]").forEach((x) => { x.onclick = () => { BB.menu = x.dataset.bbm; BB.np = null; bbCells(); }; });
  d.querySelectorAll("[data-bbc]").forEach((x) => { x.onclick = () => { BB.cell = +x.dataset.bbc; bbDlg(); }; });
  d.querySelectorAll("[data-bbnp]").forEach((x) => { x.onclick = () => { BB.np = { name: "", key: "", copy: b.menus[b.menus.length - 1] || "", cell: null }; bbDlg(); }; });
  if (BB.np) {
    d.querySelectorAll("[data-npc]").forEach((x) => { x.onclick = () => { BB.np.cell = +x.dataset.npc; bbDlg(); }; });
    $("#np-name").onchange = (e) => { BB.np.name = e.target.value; BB.np.key = BB.np.name.trim() ? slug(S.st.mod_id + " " + BB.np.name + " page") : ""; bbDlg(); };
    $("#np-copy").onchange = (e) => { BB.np.copy = e.target.value; };
    $("#np-cancel").onclick = () => { BB.np = null; bbDlg(); };
    $("#np-ok").onclick = async () => {
      try {
        BB.pages = await api("new_page", null, { key: BB.np.key, name: BB.np.name, copy: BB.np.copy, cell: BB.np.cell, unit: b.squad });
      } catch (e) { $("#np-msg").textContent = msgText(e); return; }
      BB.menu = BB.np.key; BB.np = null;
      toast("ok", "Made the page", "Now pick a button on it for your building.");
      await bbCells();
    };
  }
  $("#bb-building").onchange = (e) => { BB.building = e.target.value; };
  $("#bb-name").onchange = (e) => { BB.name = e.target.value; if (!BB.keyEdited) BB.key = BB.name.trim() ? slug(S.st.mod_id + " " + BB.name) : ""; bbDlg(); };
  $("#bb-key").onchange = (e) => { BB.key = e.target.value.trim(); BB.keyEdited = !!BB.key; bbDlg(); };
  $("#bb-ok").onclick = async () => {
    let u;
    try {
      u = await api("new_building", null, { building: BB.building, key: BB.key, name: BB.name, unit: b.squad, menu: bbMenuArg(b), cell: BB.cell });
    } catch (e) { $("#bb-msg").textContent = msgText(e); return; }
    d.close();
    await refreshLists();
    await openUnit(u.key);
    toast("ok", "Made " + (u.name || u.key), (b.name || b.squad) + " can build it now.");
  };
}

