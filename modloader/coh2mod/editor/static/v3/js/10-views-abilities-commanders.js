"use strict";
/* ---------- abilities view (spec 16.3) ---------- */
const AB_RES = [["manpower", "Manpower", "MP"], ["fuel", "Fuel", "FU"], ["munition", "Munitions", "MU"], ["command", "Command points", "CP"]];
const AB_STATS = [["recharge", "Recharge", "seconds"], ["duration", "Duration", "seconds (-1 = none)"], ["delay", "Initial delay", "seconds"], ["range", "Range", "metres"]];
const AB_ACT = { targeted: "click a target", timed: "runs for a time", toggle: "on / off", always_on: "always on (passive)" };
const abEdited = () => Object.keys(S.ab.ed).length > 0;
const abCost = (c) => AB_RES.filter(([r]) => c && c[r]).map(([r, , u]) => fmtN(c[r]) + " " + u).join(" ") || "free";
function abilitiesView() {
  const A = S.ab, q = A.q.trim().toLowerCase(), facs = [["", "All"], ...Object.entries(FACTIONS).map(([k, f]) => [k, f.short, f.name])];
  const hit = (a) => (!A.fac || (a.factions || []).includes(A.fac) || a.faction === A.fac) && (!q || (a.title || a.name || "").toLowerCase().includes(q) || (a.name || a.key).toLowerCase().includes(q));
  let list;
  if (A.err) list = `<p class="muted">${esc(A.err)}</p>`;
  else if (!A.list) list = `<p class="muted">${ic("i-spin")} Reading the abilities... The first time per game version this also reads how all game units, buildings and upgrades link: a few minutes, once.</p>`;
  else {
    const own = A.list.own.filter((a) => hit({ ...a, title: a.name, name: a.key })), stock = A.list.stock.filter((a) => (A.every || a.users) && hit(a));
    const tile = (name, title, sub, on) => `<button class="tile ${on ? "on" : ""}" data-ab="${esc(name)}" title="${esc(name)}"><span class="gic">${ic("i-spark")}</span><span class="txt"><b>${esc(title || pretty(name))}</b><small>${sub}</small></span></button>`;
    const facTxt = (a) => (a.factions || []).map((f) => dot(f) + " " + esc(facOf(f).short)).join(" ");
    list = (own.length ? `<div class="side-h" style="padding:0 0 6px">Your abilities<span class="grow"></span>${own.length}</div><div class="tiles one">${own.map((a) => tile(a.key, a.name, a.pack ? "from pack " + esc(a.pack) : (a.mode === "new" ? "own, copy of " + esc(a.copy) : "game ability, given to units"), A.sel === a.key)).join("")}</div>` : "")
      + `<div class="side-h" style="padding:10px 0 6px">Game abilities<span class="grow"></span>${stock.length}</div><div class="tiles one">${stock.slice(0, 300).map((a) => tile(a.name, a.title, `${facTxt(a)}${a.factions.length ? " &middot; " : ""}${esc(a.name)}`, A.sel === a.name)).join("") || `<p class="muted">No ability matches.</p>`}</div>`
      + (stock.length > 300 ? `<p class="muted" style="font-size:12px">First 300 shown: search to see the rest.</p>` : "");
  }
  return `<div class="bv"><div class="lib-left">
    <div class="lib-bar"><div><div class="h1" style="font-size:22px">Abilities</div><div class="muted">The buttons a unit has: grenades, call-ins, stances. Cost, timers, range, and which units get them.</div></div>
      <div class="lib-row"><div class="search" style="width:220px">${ic("i-search")}<input class="input" id="abq" placeholder="Search" value="${esc(A.q)}"></div>
        <div class="facs">${facs.map(([k, t, n]) => `<button class="chip ${A.fac === k ? "on" : ""}" data-abfac="${k}" title="${esc(n || "All factions")}">${k ? dot(k) : ""}${t}</button>`).join("")}</div>
        <label class="muted" style="display:inline-flex;gap:6px;align-items:center;cursor:pointer;font-size:12px"><input type="checkbox" id="ab-every" ${A.every ? "checked" : ""}>Also abilities no unit lists (commander, AI and others)</label></div></div>
    <div class="lib-list">${list}</div></div>
    <div class="scroll" id="scroll"><div class="page">${abPage()}</div></div></div>`;
}
function abVal(p, path) {
  const e = S.ab.ed, [a, b] = path.split(".");
  if (!b) return a in e ? e[a] : (a === "name" ? p.name : p.description) ?? "";
  const own = a === "cost" ? p.cost : p.stats;
  return e[a] && b in e[a] ? e[a][b] : own[b] ?? "";
}
function abPage() {
  const A = S.ab;
  if (!A.sel) return `<div class="empty" style="margin:40px auto"><div class="big">${ic("i-spark")}</div><h3>Pick an ability</h3><p>See what it costs, its timers and which units have it. Make your own from a game one, then give it to your units.</p></div>`;
  if (A.perr) return `<div class="banner warn">${ic("i-alert")}<div><b>Could not read ${esc(A.sel)}</b><p>${esc(A.perr)}</p></div></div>`;
  const p = A.page;
  if (!p || p.key.toLowerCase() !== A.sel.toLowerCase()) return `<p class="muted">${ic("i-spin")} Reading the ability...</p>`;
  const badge = p.mode === "new" ? `<span class="badge new">Own</span>` : p.mode === "stock" ? `<span class="badge changed">Game ability, given to units</span>` : `<span class="badge stock">Game ability</span>`;
  const nu = A.nu ? `<section class="panel"><div class="panel-h"><span class="gic">${ic("i-copy")}</span><div><h3>New ability from ${esc(p.name)}</h3><small>Same effect, cost and timers until you change them</small></div></div>
      <div class="grid2" style="padding:14px"><div class="field"><span>In-game name</span><input class="input" id="nu-ab-name" value="${esc(A.nu.name)}" placeholder="like Editor Molotov"></div>
      <div class="field"><span>Key</span><input class="input mono" id="nu-ab-key" value="${esc(A.nu.key)}" placeholder="made from the name"><small>a-z, 0-9, _ and -</small></div></div>
      <div class="rq-foot"><span class="grow"></span><button class="btn ghost" data-act="ab-nu-cancel">Cancel</button><button class="btn primary" data-act="ab-create" ${A.nu.key ? "" : "disabled"}>${ic("i-plus")}Create ability</button></div></section>` : "";
  const warn = !p.can_edit ? `<div class="banner warn">${ic("i-alert")}<div><b>This is the game ability itself.</b><p>Its values stay as they are. For your own cost, timers or name, make a new one from it. You can still give it to your units below.</p></div><div class="acts"><button class="btn primary" data-act="ab-nu">${ic("i-copy")}Make a new ability from it</button></div></div>` : "";
  const num = (path, label, unit, game) => { const [a, b] = path.split("."), v = abVal(p, path), dirty = A.ed[a] && b in A.ed[a];
    return `<div class="field"><span>${label}</span><input class="input ${dirty ? "dirty" : ""}" type="number" step="any" id="abf-${path}" data-abf="${path}" value="${esc(v)}" placeholder="game: ${fmtN(game)}" ${p.can_edit ? "" : "disabled"}><small>${unit}${v !== "" && v !== null && +v !== +game ? ` &middot; game ${fmtN(game)}` : ""}</small></div>`; };
  const txt = (k, label) => `<div class="field" style="grid-column:1/-1"><span>${label}</span><input class="input ${k in A.ed ? "dirty" : ""}" id="abf-${k}" data-abf="${k}" value="${esc(abVal(p, k))}" ${p.can_edit ? "" : "disabled"}></div>`;
  const give = "give_to" in A.ed ? A.ed.give_to : p.give_to, on = "on" in A.ed ? A.ed.on : p.on;
  const units = `<datalist id="ab-units">${S.mine.map((u) => `<option value="${esc(u.squad)}">${esc(u.name || "")}</option>`).join("")}</datalist>`;
  return `${rqDatalists()}${units}<div class="ovhead"><div><div class="h1">${esc(p.name || pretty(p.key))}</div><div class="muted">${(p.factions || []).map((f) => dot(f) + " " + esc(facOf(f).name)).join(", ")}${p.factions && p.factions.length ? " &middot; " : ""}<span class="mono">${esc(p.key)}</span> ${badge}${p.copy ? ` &middot; copy of ${esc(p.copy)}` : ""}</div>
      <div class="muted" style="font-size:12px">${esc(AB_ACT[p.activation] || p.activation)}${p.hotkey ? " &middot; hotkey " + esc(p.hotkey) : ""}${p.icon_stock ? ` &middot; icon <span class="mono">${esc(p.icon_stock)}</span>` : ""}${p.icon_own ? ` &middot; own icon <span class="mono">${esc(p.icon_own)}</span>` : ""}</div></div><span class="grow"></span>
      ${p.mode === "new" ? `<button class="btn" data-act="ab-nu">${ic("i-copy")}Copy it</button>` : ""}<button class="btn ghost" data-links="${esc(p.key)}">Links</button></div>
    ${warn}${nu}
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-tag")}</span><div><h3>Name and description</h3><small>${p.can_edit ? "Shown on the button's tooltip. Empty = the game text" : "The game text"}</small></div></div>
      <div style="padding:14px;display:grid;grid-template-columns:1fr;gap:12px">${txt("name", "In-game name")}${txt("description", "Description")}
        <small class="muted">An own icon: put a 64x64 PNG in the project and write icon = "icons/name.png" in the ability's recipe.</small></div></section>
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-coin")}</span><div><h3>Cost, timers and range</h3><small>Empty = the game value</small></div></div>
      <div style="padding:14px;display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:12px">
        ${AB_RES.map(([r, t, u]) => num("cost." + r, t, u, p.cost_stock[r])).join("")}${AB_STATS.map(([f, t, u]) => num("stats." + f, t, u, p.stats_stock[f])).join("")}</div></section>
    ${abCellPanel(p)}
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-users")}</span><div><h3>Who gets it</h3><small>Units whose ability list gets this button</small></div></div>
      <div style="padding:12px;display:flex;flex-direction:column;gap:10px">
        <div>${give.length ? give.map((u, i) => `<span class="chip">${esc(u)}<button class="link" data-abgive-del="${i}" title="Remove">${ic("i-x", "width:12px")}</button></span>`).join("") : `<span class="muted">Your mod gives it to no unit.</span>`}</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap"><input class="input mono" style="flex:1;min-width:200px" id="ab-give" list="ab-units" placeholder="unit key, one of yours or a game squad"><button class="btn sm" data-act="ab-give-add">${ic("i-plus", "width:13px")}Add</button>
          <select class="input" id="ab-on" style="width:auto" title="Which list"><option value="squad" ${on === "squad" ? "selected" : ""}>on the squad</option><option value="soldier" ${on === "soldier" ? "selected" : ""}>on each soldier / the vehicle</option></select></div>
        <small class="muted">A game squad added here gets it in every match with your mod. "On each soldier" needs a unit of yours with its own soldier copy. Which list a kind of ability needs is not tested in game yet: the squad list is the safe pick.</small>
        <div class="lrow"><span class="lk">As the game reads it</span><span class="lv">${p.users.length ? p.users.map(nodeChip).join("") : `<span class="muted">No unit lists it (a commander, upgrade or the game mode may hand it out).</span>`}</span></div></div></section>
    ${abEdited() ? `<div class="rq-foot panel"><span class="state"><span class="unsaved-dot"></span>Unsaved changes</span><span class="grow"></span><button class="btn ghost" data-act="ab-undo">Undo</button><button class="btn primary" data-act="ab-save" ${A.busy ? "disabled" : ""}>${ic("i-check")}${A.busy ? "Saving..." : "Save"}</button></div>` : ""}
    ${p.requires ? `<section class="panel"><div class="panel-h"><span class="gic">${ic("i-lock")}</span><div><h3>Requirements</h3><small>What a player needs before the button works</small></div></div>${S.rq.key === p.key ? rqBody(false) : ""}</section>` : ""}`;
}
function abCellPanel(p) {
  /* where the button sits on the unit's ability card: cell = row*10 + column (proven in game 2026-11-18) */
  const A = S.ab, dirty = "cell" in A.ed, cell = dirty ? A.ed.cell : p.cell, shown = cell ?? p.cell_stock, taken = p.cells_taken || {};
  const onCard = (p.cells || []).includes(p.cell_stock);
  const grid = (p.cells || []).map((c) => { const t = taken[c] || [], me = shown === c;
    return `<button class="cell ${me ? "on" : t.length ? "taken" : "free"}" style="cursor:${p.can_edit ? "pointer" : "default"}" data-abcell="${c}" ${p.can_edit ? "" : "disabled"} title="${t.length ? "Also here: " + esc(t.join(", ")) : "Free"}"><span class="no">r${String(c)[0]} c${String(c)[1]}</span><span>${me ? esc(p.name || "This one") : t.length ? esc(t.join(", ")) : "Free"}</span></button>`; }).join("");
  return `<section class="panel"><div class="panel-h"><span class="gic">${ic("i-columns")}</span><div><h3>Button on the ability card</h3><small>${p.can_edit ? "Pick where the button sits (row, column). Grey = the spot of another button on the units it is given to (game abilities share spots too)" : "Where the game puts it"}</small></div></div>
    <div style="padding:14px;display:flex;flex-direction:column;gap:8px"><div class="menu-grid ${dirty ? "dirty" : ""}" style="grid-template-columns:repeat(4,minmax(0,1fr))">${grid}</div>
      <small class="muted">${cell === null || cell === undefined ? (onCard ? `Game spot: row ${String(p.cell_stock)[0]}, column ${String(p.cell_stock)[1]}.` : `The game value (${esc(String(p.cell_stock ?? "none"))}) is not a card spot.`) : `Your spot: row ${String(cell)[0]}, column ${String(cell)[1]}.`}${p.can_edit && cell !== null && cell !== undefined ? ` <button class="link" data-abcell="game">Use the game spot</button>` : ""}</small></div></section>`;
}
async function loadAbilities() {
  S.ab.err = null;
  try { S.ab.list = await api("abilities"); }
  catch (e) { S.ab.err = msgText(e); S.ab.list = { own: [], stock: [] }; }
  if (S.view === "abilities") renderMain();
}
async function openAb(key, keepRq) {
  if (!keepRq && abEdited() && !(await ask("Drop the unsaved changes?", "Your unsaved changes to this ability are lost.", "Drop them"))) return;
  S.ab.sel = key; S.ab.perr = null; S.ab.nu = null;
  if (!keepRq) S.ab.ed = {};
  renderMain();
  try {
    const p = await api("ability", { key });
    S.ab.page = p; S.ab.sel = p.key;
    if (p.requires && (S.rq.key !== p.key || !S.rq.dirty)) S.rq = { key: p.key, data: p.requires, draft: rqDraft(p.requires.own), dirty: false, busy: false, err: null };
    ensureNames();
  } catch (e) { S.ab.perr = msgText(e); }
  if (S.view === "abilities") renderMain();
}
async function abSave() {
  const A = S.ab, p = A.page, e = A.ed, changes = {};
  const num = (v) => v === "" || v === null || v === undefined ? null : +v;
  for (const k of ["name", "description"]) if (k in e) changes[k] = e[k].trim();
  if (e.cost) { changes.cost = {}; for (const [r] of AB_RES) { const v = r in e.cost ? e.cost[r] : p.cost[r]; if (num(v) !== null) changes.cost[r] = num(v); } }
  if (e.stats) { changes.stats = {}; for (const [f] of AB_STATS) if (f in e.stats) changes.stats[f] = num(e.stats[f]); }
  if ("give_to" in e) changes.give_to = e.give_to;
  if ("on" in e) changes.on = e.on;
  if ("cell" in e) changes.cell = e.cell;
  for (const v of [...Object.values(changes.cost || {}), ...Object.values(changes.stats || {})]) if (v !== null && isNaN(v)) { toast("err", "Not saved", "Costs, timers and range are numbers."); return; }
  if (Object.values(changes.cost || {}).some((v) => v < 0)) { toast("err", "Not saved", "Costs are 0 or more."); return; }
  A.busy = true; renderMain();
  try {
    A.page = await api("save_ability", null, { key: p.key, changes, etag: p.etag });
    A.ed = {};
    if (A.page.requires) { S.rq.data = A.page.requires; if (!S.rq.dirty) S.rq.draft = rqDraft(A.page.requires.own); }
    toast("ok", "Saved", "in " + bare(A.page.file) + ".");
    S.chk = null; loadAbilities();
  } catch (err) { toast("err", "Ability not saved", msgText(err)); }
  finally { A.busy = false; renderMain(); }
}
async function abCreate() {
  const A = S.ab, nu = A.nu;
  try {
    const p = await api("new_ability", null, { copy: A.page.key, key: nu.key, name: nu.name.trim() });
    A.nu = null; A.ed = {};
    await loadAbilities();
    await openAb(p.key, true);
    toast("ok", "Ability made", p.name + ": set its cost and timers, then give it to a unit.");
  } catch (e) { toast("err", "Ability not made", msgText(e)); }
}

/* ---------- commanders view (spec 12) ---------- */
const CM_FACS = () => [["", "All"], ...Object.entries(FACTIONS).map(([k, f]) => [k, f.short, f.name])];
const cmPts = (a) => a.points === null || a.points === undefined ? "no CP step" : fmtN(a.points) + " CP";
const cmType = (a) => a.active ? "active" : "passive";
const cmEdited = () => Object.keys(S.cm.ed).length > 0;
const cmVal = (p, k) => k in S.cm.ed ? S.cm.ed[k] : p[k] ?? "";
const cmTitle = (p) => S.cm.kind === "ability" ? p.title : p.name;     // an ability row's name is its key
function commandersView() {
  const C = S.cm, q = C.q.trim().toLowerCase(), isCmd = C.tab === "commanders";
  const hit = (x, title, name) => (!C.fac || x.faction === C.fac) && (!q || (title || "").toLowerCase().includes(q) || (name || "").toLowerCase().includes(q));
  const tile = (attr, name, title, sub, on) => `<button class="tile ${on ? "on" : ""}" ${attr}="${esc(name)}" title="${esc(name)}"><span class="gic">${ic(isCmd ? "i-group" : "i-spark")}</span><span class="txt"><b>${esc(title || pretty(name))}</b><small>${sub}</small></span></button>`;
  const fac = (x) => x.faction ? dot(x.faction) + " " + esc(facOf(x.faction).short) + " &middot; " : "";
  let list;
  if (C.err) list = `<p class="muted">${esc(C.err)}</p>`;
  else if (!C.list) list = `<p class="muted">${ic("i-spin")} Reading the commanders...</p>`;
  else if (isCmd) {
    const own = C.list.own.filter((c) => hit(c, c.name, c.key)), stock = C.list.stock.filter((c) => hit(c, c.title, c.name));
    list = (own.length ? `<div class="side-h" style="padding:0 0 6px">Your commanders<span class="grow"></span>${own.length}</div><div class="tiles one">${own.map((c) => tile("data-cmo", c.key, c.name, fac(c) + (c.pack ? "from pack " + esc(c.pack) : "own, copy of " + esc(c.copy)), C.sel === c.key)).join("")}</div>` : "")
      + `<div class="side-h" style="padding:10px 0 6px">Game commanders<span class="grow"></span>${stock.length}</div><div class="tiles one">${stock.map((c) => tile("data-cmo", c.name, c.title, fac(c) + esc(c.name), C.sel === c.name)).join("") || `<p class="muted">No commander matches.</p>`}</div>`;
  } else {
    const own = C.list.own_abilities.filter((a) => hit(a, a.title, a.name)), stock = C.list.abilities.filter((a) => hit(a, a.title, a.name));
    const sub = (a) => `${fac(a)}${esc(cmPts(a))} &middot; ${cmType(a)}`;
    list = (own.length ? `<div class="side-h" style="padding:0 0 6px">Your abilities<span class="grow"></span>${own.length}</div><div class="tiles one">${own.map((a) => tile("data-cma", a.name, a.title, (a.pack ? "from pack " + esc(a.pack) + " &middot; " : "") + sub(a), C.sel === a.name)).join("")}</div>` : "")
      + `<div class="side-h" style="padding:10px 0 6px">Game abilities<span class="grow"></span>${stock.length}</div><div class="tiles one">${stock.map((a) => tile("data-cma", a.name, a.title, sub(a), C.sel === a.name)).join("") || `<p class="muted">No ability matches.</p>`}</div>`;
  }
  return `<div class="bv"><div class="lib-left">
    <div class="lib-bar"><div><div class="h1" style="font-size:22px">Commanders</div><div class="muted">Own commanders with five abilities each, and own abilities: name, text and command points.</div></div>
      <div class="lib-row"><div class="facs"><button class="chip ${isCmd ? "on" : ""}" data-cmtab="commanders">Commanders</button><button class="chip ${isCmd ? "" : "on"}" data-cmtab="abilities">Abilities</button></div>
        <div class="search" style="width:220px">${ic("i-search")}<input class="input" id="cmq" placeholder="Search" value="${esc(C.q)}"></div>
        <div class="facs">${CM_FACS().map(([k, t, n]) => `<button class="chip ${C.fac === k ? "on" : ""}" data-cmfac="${k}" title="${esc(n || "All factions")}">${k ? dot(k) : ""}${t}</button>`).join("")}</div></div></div>
    <div class="lib-list">${list}</div></div>
    <div class="scroll" id="scroll"><div class="page">${cmPage()}</div></div></div>`;
}
function cmNewPanel(p, what) {
  const nu = S.cm.nu;
  return nu ? `<section class="panel"><div class="panel-h"><span class="gic">${ic("i-copy")}</span><div><h3>New ${what} from ${esc(cmTitle(p) || pretty(p.key))}</h3><small>The same as the game one until you change it</small></div></div>
      <div class="grid2" style="padding:14px"><div class="field"><span>In-game name</span><input class="input" id="nu-cm-name" value="${esc(nu.name)}" placeholder="${S.cm.kind === "commander" ? "like Winter Guard" : "like Field Barrage"}"></div>
      <div class="field"><span>Key</span><input class="input mono" id="nu-cm-key" value="${esc(nu.key)}" placeholder="made from the name"><small>a-z, 0-9 and _</small></div></div>
      <div class="rq-foot"><span class="grow"></span><button class="btn ghost" data-act="cm-nu-cancel">Cancel</button><button class="btn primary" data-act="cm-create" ${nu.key ? "" : "disabled"}>${ic("i-plus")}Create ${what}</button></div></section>` : "";
}
function cmHead(p, title) {
  const own = p.mode === "new";
  return `<div class="ovhead"><div><div class="h1">${esc(title || pretty(p.key))}</div><div class="muted">${p.faction ? dot(p.faction) + " " + esc(facOf(p.faction).name) + " &middot; " : ""}<span class="mono">${esc(p.key)}</span> <span class="badge ${own ? "new" : "stock"}">${own ? "Own" : "Game"}</span>${p.copy ? ` &middot; copy of ${esc(p.copy)}` : ""}</div></div><span class="grow"></span></div>`;
}
const cmStockBanner = (what) => `<div class="banner warn">${ic("i-lock")}<div><b>This is the game ${what}.</b><p>It stays as it is. Make a new one from it to change the name, the text or the rest.</p></div><div class="acts"><button class="btn primary" data-act="cm-nu">${ic("i-copy")}Make a new one from it</button></div></div>`;
const cmSaveBar = () => cmEdited() ? `<div class="rq-foot panel"><span class="state"><span class="unsaved-dot"></span>Unsaved changes</span><span class="grow"></span><button class="btn ghost" data-act="cm-undo">Undo</button><button class="btn primary" data-act="cm-save" ${S.cm.busy ? "disabled" : ""}>${ic("i-check")}${S.cm.busy ? "Saving..." : "Save"}</button></div>` : "";
const cmTextFields = (p) => `<section class="panel"><div class="panel-h"><span class="gic">${ic("i-tag")}</span><div><h3>Name and text</h3><small>What the player reads in game</small></div></div>
    <div style="padding:14px;display:flex;flex-direction:column;gap:12px">
      <div class="field"><span>In-game name</span><input class="input ${"name" in S.cm.ed ? "dirty" : ""}" id="cmf-name" data-cmf="name" value="${esc(cmVal(p, "name"))}"></div>
      <div class="field"><span>Description</span><input class="input ${"description" in S.cm.ed ? "dirty" : ""}" id="cmf-description" data-cmf="description" value="${esc(cmVal(p, "description"))}"></div></div></section>`;
function cmRowOf(name, p) {
  const n = (name || "").toLowerCase(), L = S.cm.list || { own_abilities: [], abilities: [] };
  return [...L.own_abilities, ...(p.slots || []), ...L.abilities].find((a) => a.name.toLowerCase() === n) || { name, title: "", points: null };
}
function cmPicker(p, slots) {
  const C = S.cm, q = C.pq.trim().toLowerCase(), L = C.list || { own_abilities: [], abilities: [] };
  const rows = [...L.own_abilities, ...L.abilities].filter((a) => a.faction === p.faction && (!q || (a.title || "").toLowerCase().includes(q) || a.name.toLowerCase().includes(q)));
  const taken = slots.map((s) => s.toLowerCase());
  return `<div style="padding:0 12px 12px"><div class="search" style="margin-bottom:8px">${ic("i-search")}<input class="input" id="cmpq" placeholder="Search the ${esc(facOf(p.faction).name)} abilities" value="${esc(C.pq)}"></div>
    <div class="tiles one" style="max-height:320px;overflow-y:auto">${rows.map((a) => { const at = taken.indexOf(a.name.toLowerCase()); return `<button class="tile" data-cmpick="${esc(a.name)}" ${at >= 0 ? "disabled" : ""} title="${esc(a.description || a.name)}"><span class="gic">${ic("i-spark")}</span><span class="txt"><b>${esc(a.title || pretty(a.name))}${a.own ? " (own)" : ""}</b><small>${esc(cmPts(a))} &middot; ${cmType(a)}${at >= 0 ? ` &middot; already in slot ${at + 1}` : ""}</small></span></button>`; }).join("") || `<p class="muted">No ability matches.</p>`}</div>
    <div class="rq-foot" style="padding:8px 0 0"><span class="grow"></span><button class="btn ghost" data-act="cm-pick-cancel">Cancel</button></div></div>`;
}
function cmCommanderPage(p) {
  const C = S.cm, own = p.mode === "new", slots = "slots" in C.ed ? C.ed.slots : p.slots.map((s) => s.name);
  const rows = Array.from({ length: 5 }, (_, i) => {
    const name = slots[i] || "", a = name ? cmRowOf(name, p) : null;
    return `<div class="lrow" style="align-items:center"><span class="lk">Slot ${i + 1}</span><span class="lv" style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">${a
      ? `<button class="chip lnk" data-cma="${esc(name)}" title="${esc(a.description || name)}">${esc(a.title || pretty(name))}${a.own ? " <small>own</small>" : ""}</button><span class="muted" style="font-size:12px">${esc(cmPts(a))} &middot; ${cmType(a)}</span>` : `<span class="muted">Empty</span>`}
      ${own ? `<span class="grow"></span><button class="btn sm" data-cmslot="${i}">${a ? "Change" : "Pick"}</button>` : ""}</span></div>${C.pick === i ? cmPicker(p, slots) : ""}`; }).join("");
  return `${cmHead(p, cmVal(p, "name"))}
    ${own ? "" : cmStockBanner("commander")}${cmNewPanel(p, "commander")}
    ${own ? cmTextFields(p) : `<section class="panel"><div style="padding:14px" class="muted">${esc(p.description)}</div></section>`}
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-spark")}</span><div><h3>Abilities</h3><small>The five a player unlocks with command points</small></div></div><div style="padding:12px">${rows}</div></section>
    ${cmSaveBar()}`;
}
function cmPartRow(p, field, label) {
  const name = cmVal(p, field), isOwn = p[field + "_own"], changed = field in S.cm.ed;
  return `<div class="field"><span>${label}</span><div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
      <input class="input mono ${changed ? "dirty" : ""}" style="flex:1;min-width:200px" id="cmf-${field}" data-cmf="${field}" ${field === "upgrade" ? `list="rq-up"` : ""} value="${esc(name)}" placeholder="none">
      ${p[field] ? `<span class="badge ${isOwn ? "new" : "stock"}">${isOwn ? "Own" : "Game"}</span>` : ""}
      ${p[field] && !isOwn ? `<button class="btn sm" data-cmpart="${field}" ${cmEdited() ? `disabled title="Save your changes first"` : ""}>${ic("i-copy", "width:13px")}Use an own copy</button>` : ""}
      ${field === "upgrade" && p.upgrade ? `<button class="btn sm ghost" data-cmup="${esc(p.upgrade)}">Open in Upgrades</button>` : ""}</div></div>`;
}
function cmAbilityPage(p) {
  const C = S.cm, own = p.mode === "new", pts = "command_points" in C.ed ? C.ed.command_points : p.points_own ?? "";
  const users = p.users.length ? p.users.map((u) => `<button class="chip lnk" data-cmo="${esc(u.key)}">${esc(u.name || pretty(u.key))}</button>`).join("") : `<span class="muted">No commander has it yet.</span>`;
  const notes = [];
  if (own && !p.upgrade_own && pts !== "") notes.push(`${esc(p.upgrade)} is a game upgrade: this command point change also hits every commander of your mod that uses it. Use an own copy to keep it apart.`);
  if (own && p.upgrade_own) notes.push("An own upgrade unlocks nothing by itself: name it in the Requirements of the units or abilities it should open.");
  return `${rqDatalists()}${cmHead(p, "name" in C.ed ? C.ed.name : p.title)}
    ${own ? "" : cmStockBanner("commander ability")}${cmNewPanel(p, "ability")}
    ${own ? cmTextFields({ ...p, name: p.title }) : `<section class="panel"><div style="padding:14px" class="muted">${esc(p.description)}</div></section>`}
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-coin")}</span><div><h3>Command points</h3><small>${p.active ? "Active: the player clicks it in a match" : "Passive: it unlocks something when bought"}</small></div></div>
      <div style="padding:14px;display:flex;flex-direction:column;gap:10px">${own
        ? `<div class="field" style="max-width:200px"><span>Command points</span><input class="input ${"command_points" in C.ed ? "dirty" : ""}" type="number" min="0" max="99" step="1" id="cmf-command_points" data-cmf="command_points" value="${esc(pts)}" placeholder="${p.points_game === null ? "no step" : "game: " + fmtN(p.points_game)}"><small>Whole number. Empty = as the game has it${p.points_game === null ? " (none)" : ""}</small></div>`
        : `<div class="lrow"><span class="lk">Asks for</span><span class="lv">${esc(cmPts(p))}</span></div>`}</div></section>
    ${own ? `<section class="panel"><div class="panel-h"><span class="gic">${ic("i-bolt")}</span><div><h3>What it uses</h3><small>The upgrade it buys and the ability a player clicks</small></div></div>
      <div style="padding:14px;display:flex;flex-direction:column;gap:12px">${cmPartRow(p, "upgrade", "Upgrade")}${cmPartRow(p, "ability", "Ability")}
        ${notes.map((n) => `<small class="muted">${n}</small>`).join("")}</div></section>`
      : `<section class="panel"><div class="panel-h"><span class="gic">${ic("i-bolt")}</span><div><h3>What it uses</h3></div></div><div style="padding:12px"><div class="lrow"><span class="lk">Upgrade</span><span class="lv mono">${esc(p.upgrade || "none")}</span></div><div class="lrow"><span class="lk">Ability</span><span class="lv mono">${esc(p.ability || "none")}</span></div></div></section>`}
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-group")}</span><div><h3>Commanders with it</h3></div></div><div style="padding:12px">${users}</div></section>
    ${cmSaveBar()}`;
}
function cmPage() {
  const C = S.cm;
  if (!C.sel) return `<div class="empty" style="margin:40px auto"><div class="big">${ic("i-group")}</div><h3>Pick a commander or an ability</h3><p>See what it holds and what it costs. Make your own from a game one.</p></div>`;
  if (C.perr) return `<div class="banner warn">${ic("i-alert")}<div><b>Could not read ${esc(C.sel)}</b><p>${esc(C.perr)}</p></div></div>`;
  const p = C.page;
  if (!p || p.key.toLowerCase() !== C.sel.toLowerCase()) return `<p class="muted">${ic("i-spin")} Reading...</p>`;
  return C.kind === "commander" ? cmCommanderPage(p) : cmAbilityPage(p);
}
async function loadCommanders() {
  S.cm.err = null;
  try { S.cm.list = await api("commanders"); }
  catch (e) { S.cm.err = msgText(e); S.cm.list = null; }
  if (S.view === "commanders") renderMain();
}
async function openCm(kind, key, keep) {
  if (!keep && cmEdited() && !(await ask("Drop the unsaved changes?", "Your unsaved changes on this page are lost.", "Drop them"))) return;
  const C = S.cm;
  C.kind = kind; C.sel = key; C.perr = null; C.nu = null; C.pick = null; C.pq = "";
  if (!keep) C.ed = {};
  C.tab = kind === "commander" ? "commanders" : "abilities";
  renderMain();
  try {
    const p = await api(kind === "commander" ? "commander" : "commander_ability", { key });
    if (C.sel !== key) return;                                       // another page was opened meanwhile
    C.page = p; C.sel = p.key;
    if (kind === "ability") ensureNames();
  } catch (e) { C.perr = msgText(e); }
  if (S.view === "commanders") renderMain();
}
async function cmSave() {
  const C = S.cm, p = C.page, e = C.ed, changes = {};
  for (const k of ["name", "description", "upgrade", "ability"]) if (k in e) changes[k] = e[k].trim();
  if ("slots" in e) changes.slots = e.slots;
  if ("command_points" in e) {
    const v = e.command_points;
    changes.command_points = v === "" ? null : +v;
    if (v !== "" && !(Number.isInteger(+v) && +v >= 0 && +v <= 99)) { toast("err", "Not saved", "Command points are a whole number, 0 to 99."); return; }
  }
  C.busy = true; renderMain();
  try {
    C.page = await api(C.kind === "commander" ? "save_commander" : "save_commander_ability", null, { key: p.key, changes, etag: p.etag });
    C.ed = {}; C.pick = null;
    toast("ok", "Saved", "in " + bare(p.file) + ".");
    S.chk = null; await loadCommanders();
  } catch (err) { toast("err", "Not saved", msgText(err)); }
  finally { C.busy = false; renderMain(); }
}
async function cmCreate() {
  const C = S.cm, nu = C.nu, kind = C.kind;
  try {
    const p = await api(kind === "commander" ? "new_commander" : "new_commander_ability", null, { copy: C.page.key, key: nu.key, name: nu.name.trim() });
    C.nu = null; C.ed = {}; S.chk = null;
    await loadCommanders();
    await openCm(kind, p.key, true);
    toast("ok", kind === "commander" ? "Commander made" : "Ability made", kind === "commander" ? "Pick its abilities, then test in game." : "Put it in a slot of an own commander to use it.");
  } catch (e) { toast("err", "Not made", msgText(e)); }
}
async function cmPart(field) {
  const C = S.cm, p = C.page;
  try {
    C.page = await api("own_ability_part", null, { key: p.key, field, etag: p.etag });
    S.chk = null; await loadCommanders();
    toast("ok", "Own copy made", C.page[field] + (field === "upgrade" ? ": set its cost in Upgrades, and name it in Requirements of what it should open." : "."));
  } catch (e) { toast("err", "No own copy made", msgText(e)); }
  renderMain();
}

