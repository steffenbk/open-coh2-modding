"use strict";
/* ---------- game unit library ---------- */
function libPool() {
  const q = S.lib.q.trim().toLowerCase();
  const src = S.lib.every ? S.lib.extra || [] : S.stockAll;
  return src.filter((u) => (!S.lib.fac || u.faction === S.lib.fac) && (!q || (u.name || "").toLowerCase().includes(q) || u.squad.toLowerCase().includes(q)));
}
function library() {
  const pool = libPool(), pick = S.lib.mode === "pick", sel = S.lib.sel;
  const cats = CATS.filter((c) => c !== "Buildings").map((c) => [c, pool.filter((u) => catOf(u) === c)]).filter(([, a]) => a.length);
  const facs = [["", "All"], ...Object.entries(FACTIONS).map(([k, f]) => [k, f.short, f.name])];
  const detail = !sel ? `<div class="empty" style="margin:auto"><div class="big">${ic("i-book")}</div><h3>${pick ? "Pick a base unit" : "Pick a unit"}</h3><p>${pick ? "Your new unit starts as a copy of it: same stats, weapons and model." : "See its main stats, then make a new unit from it."}</p></div>` : libDetail(sel, pick);
  return `<div class="lib"><div class="lib-left">
    <div class="lib-bar">
      ${pick ? `<div class="pickbanner"><span class="num">1</span><div style="flex:1"><b>Make a new unit: pick a base</b><div class="muted" style="font-size:12px">Choose the game unit your new unit starts from. Next you name it and pick its build-menu cell.</div></div><button class="btn sm ghost" data-act="cancel-pick">Cancel</button></div>`
        : `<div><div class="h1" style="font-size:22px">Game unit library</div><div class="muted">The stock units of Company of Heroes 2. Browse them to pick a base for a new unit.</div></div>`}
      <div class="lib-row">
        <div class="search" style="width:260px">${ic("i-search")}<input class="input" id="q" placeholder="Search by name ( / )" value="${esc(S.lib.q)}"></div>
        <div class="facs">${facs.map(([k, t, n]) => `<button class="chip ${S.lib.fac === k ? "on" : ""}" data-fac="${k}" title="${esc(n || "All factions")}">${k ? dot(k) : ""}${t}</button>`).join("")}</div>
        <span class="grow"></span>
        <label class="muted" style="display:inline-flex;gap:6px;align-items:center;cursor:pointer;font-size:12px"><input type="checkbox" id="every" ${S.lib.every ? "checked" : ""}>Also campaign and other units</label>
      </div></div>
    <div class="lib-list">${cats.length ? cats.map(([c, a]) => `<div class="cat ${S.lib.closed[c] ? "closed" : ""}"><button class="cat-h" data-cat="${esc(c)}"><span class="chev">${ic("i-down")}</span><span class="h2">${esc(c)}</span><span class="n">${a.length}</span></button>
      <div class="tiles">${a.map((u) => `<button class="tile ${sel && sel.squad === u.squad ? "on" : ""}" data-lib="${esc(u.squad)}" title="${esc(u.squad)}">${por(u, "s40")}<span class="txt"><b>${esc(u.name || u.squad)}${!u.name || dupName(u) ? ` <span class="muted" style="font-weight:400">&middot; ${esc(u.squad)}</span>` : ""}</b><small>${dot(u.faction)} ${esc(facOf(u.faction).short)} &middot; ${costText(u.cost)}${u.kind === "soldier" ? " each" : ""}</small></span></button>`).join("")}</div></div>`).join("")
      : `<div class="empty"><p>${S.lib.every && !S.lib.extra ? ic("i-spin") + " Reading..." : `No game unit matches "${esc(S.lib.q)}".`}</p></div>`}
      ${pool.length >= 300 ? `<p class="muted" style="font-size:12px;margin-top:16px">First 300 shown: search or pick a faction to see the rest.</p>` : ""}</div></div>
    <aside class="lib-detail">${detail}</aside></div>`;
}
const dupName = (u) => u.name && S.stockAll.filter((x) => x.name === u.name).length > 1;
const costText = (c) => { c = c || {}; return [c.manpower ? fmtN(r2(c.manpower)) + " MP" : "", c.fuel ? fmtN(r2(c.fuel)) + " FU" : "", c.munition ? fmtN(r2(c.munition)) + " MU" : ""].filter(Boolean).join(" ") || "no cost"; };
function libDetail(u, pick) {
  const d = S.lib.detail;
  let dl = `<p class="muted">${ic("i-spin")} Reading its stats...</p>`;
  if (d && d.error) dl = `<p class="muted">${esc(d.error)}</p>`;
  else if (d && d.unit) {
    const g = (p, path) => p ? (p.fields.find((f) => f.path === path) || {}).stock : undefined;
    const men = g(d.unit.squad, MEN), hp = g(d.unit.entity, HPP), sp = g(d.unit.entity, SPP);
    const c = u.cost || {};
    dl = `<dl class="dl">${men !== undefined ? `<dt>Men</dt><dd>${fmtN(men)}</dd>` : ""}<dt>Cost</dt><dd>${men !== undefined ? fmtN(r2(men * (c.manpower || 0))) + " MP" + (c.fuel ? ", " + fmtN(r2(men * c.fuel)) + " FU" : "") : esc(costText(c))}</dd>
      ${hp !== undefined ? `<dt>Hitpoints</dt><dd>${fmtN(hp)}${men !== undefined ? " each" : ""}</dd>` : ""}${sp !== undefined ? `<dt>Top speed</dt><dd>${fmtN(sp)} m/s</dd>` : ""}
      <dt>Built at</dt><dd>${u.building ? esc(bname(u.building)) : "not in a build menu"}</dd>
      ${d.weapons ? `<dt>Weapons</dt><dd>${d.weapons.length ? d.weapons.map((w) => esc(wTitle(w))).join(", ") : "none"}</dd>` : ""}
      <dt>Key</dt><dd class="mono" style="word-break:break-all">${esc(u.squad)}</dd></dl>`;
  }
  const b = builderOf(u.squad);
  return `<div style="display:flex;gap:12px;align-items:center">${por(u, "s72")}<div style="min-width:0"><div class="h2" style="font-size:17px">${esc(u.name || u.squad)}</div>
      <div class="muted" style="font-size:12px">${dot(u.faction)} ${esc(facOf(u.faction).name)} &middot; ${esc(catOf(u))}</div><span class="badge stock" style="margin-top:6px">${ic("i-lock", "width:11px;height:11px")}Game unit</span></div></div>
    ${dl}
    <button class="btn primary big" data-act="use-base" style="justify-content:center">${ic("i-copy")}${pick ? "Use as base" : "Make a new unit from this"}</button>
    <div class="or-line">
      ${b ? `<span>This squad builds things. <button class="link" data-act="bb">Add a building it builds</button></span>` : ""}
      <span>Or <button class="link warnlink" data-act="change-game">change the game unit itself</button>: changes it in every match with your mod.</span></div>`;
}
const builderOf = (squad) => (S.builders || []).find((b) => b.squad.toLowerCase() === String(squad).toLowerCase()) || null;
async function selectLib(squad) {
  const u = libPool().find((x) => x.squad === squad) || stockRow(squad);
  if (!u) return;
  S.lib.sel = u;
  S.lib.detail = null;
  renderMain();
  const d = {};
  try {
    d.unit = await api("unit", { key: u.squad });
    try { d.weapons = d.unit.entity ? (await api("weapons", { key: u.squad })).weapons : []; } catch (e) { d.weapons = null; }
  } catch (e) { d.error = msgText(e); }
  if (S.lib.sel === u) { S.lib.detail = d; if (S.view === "library") renderMain(); }
}

/* ---------- unit page ---------- */
function uheadHtml() {
  const d = S.draft;
  const row = d ? d.base : S.u.row, data = d ? null : S.u.data;
  const f = facOf(d ? d.base.faction : data.faction || row.faction);
  const u = { kind: row.kind || (data && data.kind) || "", name: row.name, faction: d ? d.base.faction : data.faction || row.faction };
  const title = d ? (d.name || "New unit") : data.name || S.u.key;
  const building = data && data.kind === "building";
  const badge = d ? `<span class="badge dirty">Not made yet</span>` : data.mode === "new"
    ? `<span class="badge custom">Custom ${building ? "building" : "unit"}</span>${building ? "" : isProgress(S.u.key) ? `<span class="badge dirty">In progress</span>` : `<span class="badge new">${ic("i-check", "width:11px;height:11px")}Finished</span>`}`
    : data.mode === "stock" ? `<span class="badge changed">Changed game unit</span>` : `<span class="badge stock">Game unit, not changed yet</span>`;
  let slot = "";
  if (d) slot = d.slot !== null ? `${esc(bname(d.bld))}, ${cellLabel(d.slot)}` : "no cell yet";
  else if (building) slot = data.build_by ? "Built by " + esc(sname(data.build_by.unit)) : data.faction ? "No unit builds it yet" : "Map building";
  else if (data.build_at) slot = `${esc(bname(bare(data.build_at.building)))}, ${cellLabel(data.build_at.slot)}`;
  const what = d ? "Copy of " + esc(d.base.name || d.base.squad) : data.mode === "new" ? "Copy of " + esc(building ? pretty(bare(data.squad.rel)) : baseName(S.u.key)) : "Game unit";
  const key = d ? (d.key || "...") : S.u.key;
  const acts = (d ? "" : `<button class="btn" data-cpwith="${esc(S.u.key)}">${ic("i-columns")}Compare</button>`) + (!d && data.blender_asset ? `<button class="btn" data-act="model-open">${ic("i-cube")}Open its model in Blender</button>` : "");
  return `<div class="uhead" style="--hc:${f.hc}">${por(u, "s72")}
    <div class="t"><h1><span class="h1">${esc(title)}</span>${badge}</h1>
      <div class="facts">${dot(u.faction)} ${esc(f.short)} <span class="sep">&middot;</span> ${esc(building ? "Building" : catOf(u))} <span class="sep">&middot;</span> ${what}${slot ? ` <span class="sep">&middot;</span> ${slot}` : ""}</div>
      <span class="keypill mono" title="Key: its name inside the mod files"><span>${esc(key)}</span><button data-act="copykey" title="Copy key">${ic("i-copy", "width:13px;height:13px")}</button></span></div>
    <div class="acts">${acts}</div></div>${!d && data.pack ? `<div class="banner warn" style="margin:0 24px 10px">${ic("i-lock")}<div><b>From pack ${esc(data.pack)}</b><p>Your mod depends on this pack, so its objects are read-only here and a save is refused. Copy the pack into your project to change them, or make a new unit from this one.</p></div><div class="acts"><button class="btn" data-nav="packs">Open Packs</button></div></div>` : ""}${!d && S.outside ? outsideBanner() : ""}`;
}
// an unchanged game unit: fields locked until "Change the game unit itself" (UX audit #15: one keystroke away from
// changing the unit in every match)
const gameLocked = () => !!(S.u && !S.draft && !S.u.data.mode && !S.u.unlocked);
/* ---------- files changed outside the editor (UX audit #11) ---------- */
const outsideBanner = () => `<div class="banner warn" style="margin:0 24px 10px">${ic("i-alert")}<div><b>${esc(S.outside.map(bare).join(", "))} changed outside the editor</b><p>A Blender export or a hand edit wrote new values. Saving now would fail: reload to see them (your unsaved edits here are lost).</p></div><div class="acts"><button class="btn primary" data-act="outside-reload">${ic("i-reset")}Reload</button><button class="btn ghost" data-act="outside-later">Not now</button></div></div>`;
async function watchFiles() {
  if (!S.u || S.draft || S.saving || S.busy || S.outside || document.hidden) return;
  const files = Object.keys(S.etags || {});
  if (!files.length) return;
  let now;
  try { now = await api("etags", { files: files.join("|") }); } catch (e) { return; }
  if (!S.u || S.saving || S.busy || S.outside) return;
  const changed = files.filter((f) => f in now && now[f] !== S.etags[f] && now[f] !== (S.outsideSeen || {})[f]);
  if (!changed.length) return;
  if (!nDirty()) {
    try { await reloadUnit(); } catch (e) { return; }
    renderAll();
    toast("info", "Read again", changed.map(bare).join(", ") + " changed outside the editor (a Blender export or a hand edit): showing the new values.");
    return;
  }
  S.outside = changed; S.outsideNow = now;
  renderMain();
}
setInterval(watchFiles, 3000);
function unitView() {
  if (!S.draft && !S.u) return `<div class="scroll"><div class="page"><p class="muted">No unit open.</p></div></div>`;
  if (!showsSteps()) return finishedView();
  if (!STEPS.find((s) => s[0] === S.step)) S.step = STEPS[0][0];
  const key = S.draft ? null : S.u.key;
  const foot = S.draft ? "Nothing is made until you press Create." : S.guided && !isProgress(key)
    ? `This unit is finished; the steps are only a guide here. <button class="link" data-act="unguide">Back to its overview</button>`
    : "Work top to bottom, or click any step. The unit counts as finished after its first Test in game from step 6.";
  return uheadHtml() + `
  <div class="uwork"><nav class="rail"><div class="rail-h">${S.draft ? "New unit" : S.guided && !isProgress(key) ? "Steps (walk-through)" : "Steps"}</div><div class="steps">
    ${STEPS.map(([id, label], i) => { const [st, sub] = stepState(key, id), curr = S.step === id;
      return `<button class="step ${st} ${curr ? "cur" : ""}" data-step="${id}" ${st === "locked" ? "disabled" : ""}><span class="bul">${st === "done" && !curr ? ic("i-check") : i + 1}</span>
        <span class="st"><b>${label}${id === "model" ? ' <span class="muted" style="font-weight:400">(optional)</span>' : ""}</b><small class="${st === "done" ? "d" : st === "unsaved" ? "u" : ""}">${esc(sub)}</small></span></button>`; }).join("")}
    </div><div class="rail-foot">${foot}</div></nav>
    <div class="content"><div class="scroll" id="scroll"><div class="page" style="max-width:1000px">${stepBody()}</div></div>${actionBar()}</div></div>`;
}
function stepBody() {
  const head = (t, p) => `<div class="stephead"><div><div class="k">Step ${STEPS.findIndex((s) => s[0] === S.step) + 1} of ${STEPS.length}</div><div class="h1" style="font-size:22px">${t}</div>${p ? `<p>${p}</p>` : ""}</div></div>`;
  switch (S.step) {
    case "base": return head("Base", "Your unit started as a copy of this game unit: same stats, weapons and model. The game unit stays as it is.") + baseBody();
    case "name": return S.draft ? head("Name and build menu", "What players see, and where they build it.") + nameForm() : head("Name and build menu", "Set when the unit was made.") + nameDone();
    case "stats": return head("Stats", "The stats that matter most, grouped by what they do. Every other value is under All fields at the bottom.") + statsBody();
    case "weapons": return head("Weapons", "Pick a weapon to change its stats, sound and look.") + weaponsBody();
    case "model": return head("Model (optional)", "A new look for the unit comes from Blender. Skip this step to keep the game model.") + modelBody();
    case "test": return head("Test in game", "Builds the mod and starts Company of Heroes 2 with it.") + testBody();
  }
  return "";
}
function baseBody() {
  const b = S.draft ? S.draft.base : stockRow(bare(S.u.data.squad.rel)) || { squad: bare(S.u.data.squad.rel), name: baseName(S.u.key), faction: S.u.data.faction, kind: S.u.row.kind, cost: {} };
  const ws = S.draft ? null : (S.u.weapons ? S.u.weapons.weapons : []);
  return `<section class="panel"><div class="uhead" style="border-bottom:0;background:transparent;--hc:${facOf(b.faction).hc}">${por(b, "s56")}<div class="t"><div class="h2">${esc(b.name || b.squad)}</div>
      <div class="facts">${dot(b.faction)} ${esc(facOf(b.faction).name)} &middot; ${esc(catOf(b))} &middot; built at ${esc(bname(b.building) || "-")}</div></div>
      <button class="btn sm" data-act="see-base" data-key="${esc(b.squad)}">See it in the library</button></div>
    <div class="checklist" style="border-top:1px solid var(--line)">
      <div class="ck">${ic("i-check", "color:var(--ok)")}<span class="txt">Stats copied<small>${esc(costText(b.cost))}${b.kind === "soldier" ? " each" : ""}</small></span></div>
      <div class="ck">${ic("i-check", "color:var(--ok)")}<span class="txt">Weapons linked<small>${ws ? (ws.length ? ws.map((w) => esc(wTitle(w))).join(", ") + ". " : "") : ""}Your unit gets its own copy of a weapon the first time you change it.</small></span></div>
      <div class="ck">${ic("i-check", "color:var(--ok)")}<span class="txt">Model and icons<small>Same as the game unit until you export a new model from Blender (step 5).</small></span></div>
    </div></section>`;
}
function slotsOf(building) {
  const k = String(building || "").toLowerCase();
  if (!k) return null;
  if (!(k in S.slotCache)) {
    S.slotCache[k] = null;
    api("slots", { building: k }).then((r) => { S.slotCache[k] = r; renderMain(); }, (e) => { S.slotCache[k] = { error: msgText(e) }; renderMain(); });
  }
  return S.slotCache[k];
}
const KEYS = { 11: "Q", 12: "W", 13: "E", 14: "R", 21: "A", 22: "S", 23: "D", 24: "F", 31: "Z", 32: "X", 33: "C", 34: "V" };
function cellLabel(n) { return KEYS[n] ? `cell ${KEYS[n]} (row ${Math.floor(n / 10)}, column ${n % 10})` : `old slot ${n}`; }
function menuGrid(building, slot, readonly, name) {
  const cells = slotsOf(building);
  if (!cells) return `<p class="muted">${ic("i-spin")} Reading the build menu...</p>`;
  if (cells.error) return `<p class="muted">${esc(cells.error)}</p>`;
  return `<div class="menu-grid" style="grid-template-columns:repeat(4,minmax(0,1fr))">${cells.map((c) => {
    const me = c.slot === slot, taken = c.stock || c.mine;
    if (me && readonly) return `<span class="cell on" title="${esc(name)}"><span class="no">${KEYS[c.slot] || c.slot}</span><span>${esc(name)}</span></span>`;
    const cls = c.mine ? "mine" : c.stock ? "taken" : "free", who = c.mine ? (mineRow(c.mine) || {}).name || c.mine : c.stock ? (stockRow(c.stock) || {}).name || pretty(c.stock) : "";
    const tag = readonly ? "span" : "button";
    return `<${tag} class="cell ${cls} ${me ? "on" : ""}" ${!readonly && taken ? "disabled" : ""} data-cell="${c.slot}" title="${taken ? "Taken: " + esc(who + " (" + (c.mine || c.stock) + ")") : "Free " + cellLabel(c.slot)}"><span class="no">${KEYS[c.slot] || c.slot}</span><span>${taken ? esc(who) : me ? esc(name || "New unit") : "Free"}</span></${tag}>`; }).join("")}</div>`;
}
function nameDone() {
  const d = S.u.data, at = d.build_at;
  return `<div class="grid2"><section class="panel"><div class="panel-h"><span class="gic">${ic("i-tag")}</span><div><h3>Name</h3><small>What players see</small></div></div>
      <div class="checklist"><div class="ck"><span class="txt">In-game name<small style="color:var(--fg);font-size:14px;font-weight:700">${esc(d.name || "(none)")}</small></span></div><div class="ck"><span class="txt">Unit key<small class="mono">${esc(d.key)}</small></span></div></div></section>
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-house")}</span><div><h3>Build menu</h3><small>${at ? esc(bname(bare(at.building))) : "Not in a build menu"}</small></div></div><div style="padding:12px">${at ? menuGrid(bare(at.building), at.slot, true, d.name || d.key) : ""}</div></section></div>
    <p class="muted" style="font-size:12px;margin-top:12px">${ic("i-info", "width:13px;vertical-align:-2px")} Renaming or moving a made unit is not in the editor yet.</p>
    <section class="panel" style="margin-top:14px"><div class="panel-h"><span class="gic">${ic("i-lock")}</span><div><h3>Requirements</h3><small>What a player needs before the build button works (optional)</small></div></div>${(rqLoad(S.u.key), rqBody(false))}</section>`;
}
function draftBuildings() {
  const d = S.draft, f = d.base.faction;
  if (!(f in S.bldCache)) {
    S.bldCache[f] = null;
    api("buildings", { faction: f }).then((r) => { S.bldCache[f] = r; renderMain(); }, (e) => { S.bldCache[f] = []; toast("err", "No building list", msgText(e)); });
  }
  const all = S.bldCache[f];
  if (!all) return null;
  return all.filter((b) => b.building.endsWith("_mp") || b.building === d.bld);
}
function nameForm() {
  const d = S.draft, blds = draftBuildings();
  return `<div class="formstack"><section class="panel"><div class="panel-h"><span class="gic">${ic("i-tag")}</span><div><h3>Name</h3><small>What players see in the build menu</small></div></div>
    <div class="grid2" style="padding:14px"><div class="field"><span>In-game name</span><input class="input" id="nu-name" placeholder="${d.canName === false ? "this squad has no in-game name field" : "like Elite Conscripts"}" value="${esc(d.name)}" ${d.canName === false ? "disabled" : ""}></div>
      <div class="field"><span>Unit key</span><input class="input mono" id="nu-key" placeholder="made from the name" value="${esc(d.key)}"><small>Its name inside the mod files: a-z, 0-9, _ and -</small></div></div></section>
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-house")}</span><div><h3>Build menu</h3><small>Which building builds it, and its button there</small></div></div>
      <div style="padding:14px;display:flex;flex-direction:column;gap:12px">${!blds ? `<p class="muted">${ic("i-spin")} Reading the buildings...</p>` : `<div class="bldgs">${blds.map((b) => `<button class="bopt ${d.bld === b.building ? "on" : ""}" data-bld="${esc(b.building)}">${ic("i-house")}<span><b>${esc(bname(b.building))}</b><small>${esc(b.building)} &middot; ${b.own ? "your building" : "builds " + plural(b.units, "game unit")}</small></span></button>`).join("")}</div>`}
      ${d.bld ? menuGrid(d.bld, d.slot, false, d.name) : `<p class="muted">Pick the building first.</p>`}<small class="muted">Grey = taken by a game unit, blue = one of your units. Letters are the game's hotkeys: the grid is laid out as it shows in the game. Cell V can sit under the rally flag button.</small></div></section></div>`;
}
function statsBody() {
  const pids = ["squad", "entity"].filter(part);
  const groups = [...new Set(pids.flatMap((p) => mainRows(p).map((r) => r.m[1])))];
  const shared = S.u.data.entity && S.u.data.entity.shared ? sharedBanner() : "";
  return shared + `<div class="legend"><span><i style="background:var(--own)"></i>Your value (saved)</span><span><i style="background:var(--dirty)"></i>Not saved yet</span><span>Grey = game value</span></div>
    <div class="cards">${groups.map((g) => card(g, pids.flatMap((p) => mainRows(p, [g])), g === "cost" ? costLine() : "")).join("")}</div>
    ${groups.length ? "" : `<p class="muted">No main stats here: open All fields below.</p>`}
    ${topicsOf().map((t) => { const n = blockRows(t.id).filter((r) => ownF(r.pid, r.f)).length;
      return `<section class="panel" style="margin-top:14px"><div class="panel-h"><span class="gic">${ic(TOPIC_ICONS[t.id] || "i-list")}</span><div><h3>${esc(t.title)}</h3></div><span class="right">${n ? `<span class="badge changed">${n} changed</span>` : ""}</span></div>${topicBody(t)}</section>`; }).join("")}
    ${advanced(unitParts())}`;
}
const unitParts = () => [["squad", S.u.data.kind === "building" ? "Building" : "Squad"], ...(S.u.data.entity ? [["entity", S.u.row.kind === "soldier" ? "Soldier" : S.u.row.kind === "vehicle" ? "Vehicle" : "Soldier / vehicle"]] : [])];
const sharedBanner = () => `<div class="banner warn">${ic("i-alert")}<div><b>You are changing the game unit itself.</b><p>Every ${esc(S.u.data.name || S.u.key)} in a match with your mod changes. Its soldier/vehicle is a game one too: those stats also change every other squad that uses it.</p></div></div>`;
function costLine() {
  const men = field("squad", MEN), ep = S.u.data.entity ? "entity" : "squad", mp = field(ep, MPP), t = field(ep, BTP);
  if (!men || !mp) return "";
  const n = numOf("squad", men);
  return `Squad total: ${fmtN(n)} men x ${fmtN(numOf(ep, mp))} MP = <b>${fmtN(r2(n * numOf(ep, mp)))} MP</b>${t ? `, built in <b>${fmtN(r2(n * numOf(ep, t)))} s</b>` : ""} (game: ${fmtN(r2(men.stock * mp.stock))} MP)`;
}
function card(g, rows, foot) {
  const [t, icn, sub] = GROUPS[g], n = rows.filter((r) => ownF(r.pid, r.f) || (r.f2 && ownF(r.pid, r.f2))).length;
  return `<section class="panel"><div class="panel-h"><span class="gic">${ic(icn)}</span><div><h3>${t}</h3><small>${sub}</small></div><span class="right">${n ? `<span class="badge changed">${n} changed</span>` : ""}</span></div>
    ${rows.map(srow).join("")}${foot ? `<div class="card-f">${ic("i-info")}<span>${foot}</span></div>` : ""}</section>`;
}
function hintOf(r) {
  if (r.m[3]) return r.m[3];
  const kind = S.u.row.kind;
  if (r.m[1] === "cost" && r.pid === "entity" && field("squad", MEN)) return "Per man";
  if (r.m[0] === HPP) return S.u.data.kind === "building" ? "Building health" : kind === "vehicle" ? "Hull health" : kind === "soldier" ? "Health of one soldier" : "";
  if (r.m[0] === SPP) return kind === "vehicle" ? "On open ground" : "Running speed";
  return "";
}
function srow(r) {
  const { pid, m, f, f2 } = r, ro = readonlyPid(pid);
  const own = ownF(pid, f) || (f2 && ownF(pid, f2)), dirty = dirtyF(pid, f) || (f2 && dirtyF(pid, f2)), err = badErr(pid, f, f2);
  let delta = "";
  if (!f2 && own && isNum(f) && Number.isFinite(numOf(pid, f))) {
    delta = f.stock === 0 ? `<span class="delta up">was 0</span>` : (() => { const d = (numOf(pid, f) - f.stock) / f.stock * 100; return `<span class="delta ${d > 0 ? "up" : "down"}">${d > 0 ? "+" : ""}${Math.round(d)}%</span>`; })();
  }
  const st = f2 ? `${fmtN(f.stock)}-${fmtN(f2.stock)}` : fmtN(f.stock);
  const inp = (x, lab) => x.type === "bool"
    ? `<select class="select" data-pid="${esc(pid)}" data-path="${esc(x.path)}" aria-label="${esc(lab)}" ${gameLocked() ? "disabled" : ""}>${["true", "false"].map((b) => `<option ${String(shown(pid, x)) === b ? "selected" : ""}>${b}</option>`).join("")}</select>`
    : `<input data-pid="${esc(pid)}" data-path="${esc(x.path)}" value="${esc(fmtV(x, shown(pid, x)))}" aria-label="${esc(lab)}" ${isNum(x) ? "" : `style="text-align:left;font-weight:500"`} ${gameLocked() ? "disabled" : ""}>`;
  const val = ro ? `<div class="ro">${f2 ? fmtN(Number(shown(pid, f))) + " - " + fmtN(Number(shown(pid, f2))) : fmtN(Number(shown(pid, f)))}<span class="u">${m[4]}</span></div>`
    : f2 ? `<div class="val pair">${inp(f, m[2] + " min")}<span class="dash">-</span>${inp(f2, m[2] + " max")}<span class="u">${m[4]}</span></div>`
    : `<div class="val">${inp(f, m[2])}<span class="u">${m[4]}</span></div>`;
  const hint = hintOf(r);
  return `<div class="srow ${err ? "bad" : dirty ? "dirty" : own ? "own" : ""}"><div class="slabel"><span class="l">${esc(m[2])}<button class="info-btn" data-tip="${esc(pid)}" data-tpath="${esc(f.path)}">${ic("i-info")}</button></span>${err ? `<span class="err">${esc(err)}</span>` : hint ? `<span class="h">${esc(hint)}</span>` : ""}</div>
    ${val}<div class="stock">${own || dirty ? "game " + st : "= game"}${delta}</div>
    <button class="row-btn" data-reset="${esc(pid)}" data-rpath="${esc(f.path)}" ${f2 ? `data-rpath2="${esc(f2.path)}"` : ""} ${(!own && !dirty) || ro ? "disabled" : ""} title="Back to the game value">${ic("i-reset")}</button></div>`;
}
function advanced(parts) {
  const total = parts.reduce((n, [pid]) => n + (part(pid) ? part(pid).fields.filter((f) => f.own !== null).length : 0), 0);
  if (!S.adv) return `<div class="adv"><button class="adv-toggle" data-act="adv">${ic("i-list")}<span><b>All fields (advanced)</b> &middot; every value with the game's help text, search and raw paths${total ? ` &middot; <span style="color:var(--own)">${total} changed</span>` : ""}</span><span class="grow"></span>${ic("i-down")}</button></div>`;
  const pe = parts.find((x) => x[0] === S.afPart) || parts[0], pid = pe[0], p = part(pid), ro = readonlyPid(pid);
  const q = S.afQ.trim().toLowerCase();
  const rows = p.fields.filter((f) => (!f.readonly || q) && (!S.afChanged || f.own !== null || dirtyF(pid, f))
    && (!q || [f.path, f.help, (MAIN.get(f.path) || [])[2]].join(" ").toLowerCase().includes(q)));
  const by = {};
  for (const f of rows.slice(0, 300)) { const top = f.path.split(".")[0]; (by[top] = by[top] || []).push(f); }
  return `<div class="adv"><section class="panel"><div class="panel-h"><span class="gic">${ic("i-list")}</span><div><h3>All fields</h3><small>Every value of the blueprint. Raw game paths, for experienced modders.</small></div><span class="right"><button class="btn sm ghost" data-act="adv">Hide ${ic("i-up")}</button></span></div>
    <div class="adv-bar">${parts.length > 1 ? `<div class="subtabs">${parts.map(([k, t]) => `<button class="${k === pid ? "on" : ""}" data-afpart="${esc(k)}">${esc(t)}</button>`).join("")}</div>` : ""}<span class="grow"></span>
      <div class="search" style="width:260px">${ic("i-search")}<input class="input" id="afq" placeholder="Search names, paths, help" value="${esc(S.afQ)}"></div>
      <label class="chip ${S.afChanged ? "on" : ""}"><input type="checkbox" id="afchg" ${S.afChanged ? "checked" : ""} hidden>Changed only</label></div>
    ${Object.entries(by).map(([top, fs]) => `<div class="af-top">${esc(top)}</div>${fs.map((f) => afrow(pid, f, ro)).join("")}`).join("") || `<div class="empty"><p>No field matches.</p></div>`}
    <div class="card-f">${rows.length > 300 ? `First 300 of ${rows.length} fields: narrow the search.` : `${plural(rows.length, "field")} shown of ${p.fields.length}.`} Links to other game files show only when you search.</div></section></div>`;
}
function afrow(pid, f, ro) {
  const own = ownF(pid, f), dirty = dirtyF(pid, f), ed = !ro && !f.readonly, v = shown(pid, f);
  const name = f.path.split(".").pop().replace(/\[\d+\]/g, "").replace(/_/g, " ");
  let input;
  if (!ed) input = `<div class="ro" style="justify-content:flex-start;overflow:hidden"><span class="mono" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(fmtV(f, v))}">${esc(fmtV(f, v))}</span></div>`;
  else if (f.type === "bool") input = `<select class="select" data-pid="${esc(pid)}" data-path="${esc(f.path)}">${["true", "false"].map((b) => `<option ${String(v) === b ? "selected" : ""}>${b}</option>`).join("")}</select>`;
  else input = `<div class="val"><input data-pid="${esc(pid)}" data-path="${esc(f.path)}" value="${esc(fmtV(f, v))}" style="${isNum(f) ? "" : "text-align:left;font-weight:500"}" ${gameLocked() ? "disabled" : ""}></div>`;
  return `<div class="afrow ${dirty ? "dirty" : own ? "own" : ""}"><div style="min-width:0"><div class="nm">${esc(name)}${MAIN.has(f.path) ? `<span class="tag-main" title="Also in the cards above: ${esc(MAIN.get(f.path)[2])}">MAIN STAT</span>` : ""}${f.readonly ? `<span class="badge stock">link</span>` : ""}</div>
    <div class="path">${esc(f.path)}</div>${f.help ? `<div class="help">${esc(f.help)}</div>` : ""}</div>
    ${input}<div class="stock" title="${esc(fmtV(f, f.stock))}">${own ? "game " + esc(fmtV(f, f.stock)) : "= game"}</div><button class="row-btn" data-reset="${esc(pid)}" data-rpath="${esc(f.path)}" ${(!own && !dirty) || !ed ? "disabled" : ""} title="Back to the game value">${ic("i-reset")}</button></div>`;
}

/* ---------- weapons ---------- */
const wgroups = () => S.u && S.u.weapons ? S.u.weapons.weapons : [];
const curW = () => { const gs = wgroups(); return gs[S.wi] || gs[0] || null; };
const wSource = (g) => g.shown ? g.shown.from.join(", ") : g.labels.map((x) => x.replace(/^hardpoint \d+( table \d+)?$/, "carried from the start")).filter((x, i, a) => a.indexOf(x) === i).join(", ");
// in-game name of the item that carries it when there is one (weapons have none), else the tidied key (UX audit #12)
const wTitle = (g) => (g.shown && g.shown.title) || pretty(g.weapon);
function weaponsBody() {
  const gs = wgroups();
  if (!S.u.data.entity) return `<section class="panel empty"><p>This unit has no soldier/vehicle table, so no weapons here.</p></section>`;
  if (!gs.length) return `<section class="panel empty"><div class="big">${ic("i-target")}</div><h3>No weapons</h3><p>This soldier/vehicle carries no weapon of its own.</p></section>`;
  if (S.u.data.mode !== "new") return `<section class="panel empty"><div class="big">${ic("i-lock")}</div><h3>Game weapons are shared</h3><p>A game weapon is used by many units, so it cannot change here: ${gs.map((g) => esc(wTitle(g))).join(", ")}. Make a new unit from ${esc(S.u.data.name || S.u.key)} to give it its own weapons.</p><button class="btn" data-act="new-from-cur">${ic("i-copy")}Make a new unit from it</button></section>`;
  const g = curW(), w = S.u.w[g.weapon], pid = "w:" + g.weapon;
  const list = gs.map((x, i) => `<button class="wcard ${x === g ? "on" : ""}" data-wi="${i}"><span class="wic"><svg><use href="#${S.u.row.kind === "soldier" ? "art-rifle" : "art-smg"}"/></svg></span><span style="min-width:0"><b>${esc(wTitle(x))}</b><small>${esc(wSource(x))}</small>
    <span class="bd">${x.copy ? `<span class="badge changed">Own copy</span>` : x.linked ? `<span class="badge stock" title="${esc(x.linked)}">Linked by hand</span>` : `<span class="badge stock">Game weapon</span>`}${editsOf("w:" + x.weapon) && nDirty((p) => p === "w:" + x.weapon) ? `<span class="badge dirty">Unsaved</span>` : ""}</span></span></button>`).join("");
  let body;
  if (S.wtab === "stats") {
    const sw = w && w.shared_with && w.shared_with.length ? w.shared_with : null;
    const note = !w ? "" : g.linked ? `It points at ${esc(g.linked)} by hand: change it in the recipe file.` : sw ? `${esc(w.copy)} is also used by ${esc(sw.join(", "))}: edit it in the recipe file.`
      : !g.copy ? (g.items && g.items.length ? "Your first saved change gives this unit its own copy of this weapon and of the item/upgrade that hands it out." : "Your first saved change gives this unit its own copy of this weapon. Other units keep the game weapon.") : "";
    body = `${note ? `<p class="note-line">${ic("i-info")}${note}</p>` : ""}<div class="wstack">${["firepower", "reach", "rate"].map((gr) => { const rows = mainRows(pid, [gr]); return rows.length ? card(gr, rows) : ""; }).join("")}</div>${w ? advanced([[pid, wTitle(g)]]) : ""}`;
  } else body = soundLook(g);
  return `<div class="wlayout"><div class="wlist">${list}</div><div style="min-width:0">
    <div class="whead"><div class="h2">${esc(wTitle(g))}</div>${g.copy ? `<span class="badge changed">Own copy</span>` : ""}<span class="grow"></span>
      <div class="subtabs"><button class="${S.wtab === "stats" ? "on" : ""}" data-wtab="stats">Stats</button><button class="${S.wtab === "sl" ? "on" : ""}" data-wtab="sl">Sound &amp; look</button></div></div>
    <div class="whead" style="margin-top:-4px"><span class="keypill mono" style="margin:0"><span>${esc(g.copy || g.weapon)}</span></span><span class="grow"></span>
      ${g.copy && w && !w.readonly ? `<button class="btn sm ghost danger" data-act="wstock">${ic("i-reset")}Back to game weapon</button>` : ""}</div>${body}</div></div>`;
}
function slOf(g) {
  const k = g.weapon;
  if (!(k in S.u.sl)) {
    S.u.sl[k] = null;
    const key = S.u.key;
    api("sound_look", { key, weapon: k }).then((s) => { if (S.u && S.u.key === key) { S.u.sl[k] = s; mergeEtags(s.etags); renderMain(); } },
      (e) => { if (S.u && S.u.key === key) { S.u.sl[k] = { error: msgText(e) }; renderMain(); } });
  }
  return S.u.sl[k];
}
function soundLook(g) {
  const w = S.u.w[g.weapon];
  if (!g.copy) return `<section class="panel empty"><div class="big">${ic("i-speaker")}</div><h3>${esc(S.u.data.name || S.u.key)} still uses the game's ${esc(wTitle(g))}</h3><p>Give it its own copy to change how it sounds and looks. Other units keep the game weapon.</p><button class="btn" data-act="wcopy" ${!w || w.readonly ? "disabled" : ""}>${ic("i-copy")}Give it its own copy</button></section>`;
  const s = slOf(g);
  if (!s) return `<section class="panel empty"><p class="muted">${ic("i-spin")} Reading the game's sounds and effects (the first time takes a minute or two)...</p></section>`;
  if (s.error) return `<section class="panel empty"><p>${esc(s.error)}</p></section>`;
  if (s.readonly) return `<section class="panel empty"><p>${esc(s.copy)} is shared or linked by hand: change its sound and look in the recipe file.</p></section>`;
  const m = s.model || { current: null, options: [] };
  const models = m.options.map((o) => `<tr class="${m.current === o.name ? "own" : ""}"><td><b>${esc(o.name)}</b></td><td>${Number(o.verts).toLocaleString("en")} vertices</td><td>${o.edited_texture ? `<span class="badge new">Edited texture</span>` : `<span class="muted">Game texture</span>`}</td><td class="acts">${m.current === o.name ? `<span class="badge changed">In use</span>` : `<button class="btn sm" data-model="${esc(o.name)}">Use this</button>`}</td></tr>`).join("");
  const now = (x) => x.effect ? `<b>Own effect ${esc(x.effect.key)}</b><span class="mono">copy of ${esc(x.effect.copy)}</span>`
    : x.pick ? `<b>${x.own_wav ? esc(wavText(x.pick)) : esc(bare(x.pick))}</b><span class="mono" title="${esc(x.stock)}">game: ${esc(bare(x.stock))}</span>`
    : `<span>Game ${x.kind === "sound" ? "sound" : "effect"}</span><span class="mono" title="${esc(x.stock)}">${esc(bare(x.stock))}</span>`;
  const tex = (x) => x.effect ? x.effect.textures.map((t) => `<tr class="sub"><td></td><td colspan="2" class="muted" style="font-size:12px">${esc(t.name)}: ${t.can_repaint ? (t.painted ? "painted" : "not painted yet") : "cannot repaint (" + esc(t.why) + ")"} &middot; <span class="mono">${esc(t.png)}</span> <button class="link" data-openf="${esc(t.png)}">Open folder</button></td></tr>`).join("") : "";
  return `<p class="note-line">${ic("i-check", "color:var(--ok)")}Sound &amp; look changes are saved at once.</p><div class="wstack">
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-cube")}</span><div><h3>Look</h3><small>Which gun the soldiers hold</small></div></div>
      <div class="srow" style="grid-template-columns:minmax(0,1fr) minmax(0,240px)"><div class="slabel"><span class="l">Look like</span><span class="h">Borrow the gun and animations of another weapon</span></div>
        <select class="select" data-look>${[{ weapon: "" }, ...s.look_options].map((o) => `<option value="${esc(o.weapon)}" ${(s.look || "") === o.weapon ? "selected" : ""}>${esc(o.weapon ? pretty(o.weapon) : "Same as the game")}</option>`).join("")}</select></div>
      ${s.stock_gun ? `<div class="model-now"><div class="thumb">${ic("i-cube")}</div><div style="min-width:0;flex:1"><b>Gun model: ${esc(m.current || "game model")}</b><div class="muted" style="font-size:12px">${m.current ? "Exported from Blender into this project" : m.options.length ? "Gun models exported from Blender for this gun" : "No gun model of this gun in the project yet (export one from Blender)"}</div></div>
        ${m.current ? `<button class="btn sm ghost" data-act="mstock">${ic("i-reset")}Back to game model</button>` : ""}<button class="btn sm" data-act="mpick" ${m.options.length ? "" : "disabled"}>${S.modelPick ? "Hide" : "Change"} model</button></div>
      ${S.modelPick && m.options.length ? `<table class="t"><thead><tr><th>Gun model in this project</th><th>Size</th><th>Texture</th><th></th></tr></thead><tbody>${models}</tbody></table>` : ""}`
      : `<p class="muted" style="padding:0 14px 12px;font-size:12px">The gun model of this weapon is not in the soldier's gear: only the look can change.</p>`}</section>
    ${s.slots.length ? `<section class="panel"><div class="panel-h"><span class="gic">${ic("i-speaker")}</span><div><h3>Sounds &amp; effects</h3><small>What you hear and see when it fires</small></div><span class="right">${s.slots.some((x) => x.pick) ? `<button class="btn sm ghost" data-act="slstock">${ic("i-reset")}All back to game</button>` : ""}</span></div>
      <table class="t"><thead><tr><th style="width:150px">Slot</th><th>Now</th><th></th></tr></thead><tbody>${s.slots.map((x, i) => `<tr class="${x.pick ? "own" : ""}"><td><b style="display:flex;gap:8px;align-items:center" title="${esc(x.key)}">${ic(x.kind === "sound" ? "i-speaker" : "i-spark")}${esc(x.label)}</b></td>
        <td><div class="now">${now(x)}</div></td>
        <td class="acts">${x.kind === "sound" ? `<button class="btn sm ghost icon" title="Listen to the game sound" data-listen="${esc(x.stock)}">${ic("i-play", "fill:currentColor;stroke:none;width:12px")}</button>`
          : !x.effect ? `<button class="btn sm ghost" ${x.repaint && x.repaint.ok ? "" : "disabled"} data-repaint="${i}" title="${esc(x.repaint && !x.repaint.ok ? x.repaint.why : "Export its textures as PNG to paint")}">${ic("i-brush")}Repaint</button>` : ""}
          <button class="btn sm" data-slot="${i}">Change</button>${x.pick ? `<button class="btn sm ghost icon" data-slotreset="${i}" title="Back to the game ${x.kind === "sound" ? "sound" : "effect"}">${ic("i-reset")}</button>` : ""}</td></tr>${tex(x)}`).join("")}</tbody></table></section>` : ""}</div>`;
}
function wavText(pick) {
  const names = (Array.isArray(pick) ? pick : [pick]).map((p) => String(p).split(/[\\/]/).pop());
  return (names.length > 1 ? "Your WAVs: " : "Your WAV: ") + names.join(", ");
}

/* ---------- model, test ---------- */
function modelBody() {
  const d = S.u.data;
  if (d.blender_asset) return `<section class="panel"><div class="model-now" style="border-top:0"><div class="thumb" style="width:96px;height:64px">${ic("i-cube", "width:26px;height:26px")}</div>
      <div style="flex:1;min-width:0"><b>Own model from Blender</b><div class="muted" style="font-size:12px">Asset ${esc(d.blender_asset)}. The build uses this model instead of the game one.</div></div>
      <button class="btn" data-act="model-open">${ic("i-cube")}Open its model in Blender</button></div></section>
    <p class="muted" style="font-size:12px">${ic("i-info", "width:13px;vertical-align:-2px")} Gun models are picked per weapon: Weapons, Sound &amp; look.</p>`;
  const bul = (n) => `<span class="bul" style="width:24px;height:24px;border-radius:50%;border:2px solid var(--line-3);display:grid;place-items:center;font-weight:800;font-size:11px;flex:none">${n}</span>`;
  return `<section class="panel checklist">
      <div class="ck">${bul(1)}<span class="txt">Open this project in Blender<small>Starts Blender with the CoH2 Tools add-on if it is closed.</small></span><button class="btn" data-pipe="blender">${ic("i-cube")}Open in Blender</button></div>
      <div class="ck">${bul(2)}<span class="txt">CoH2 tab: start from ${esc(baseName(S.u.key))}<small>Press N over the 3D view to see the CoH2 tab. Edit the model.</small></span></div>
      <div class="ck">${bul(3)}<span class="txt">Check, then Export with unit key ${esc(S.u.key)}<small>This turns green once the model is in the project.</small></span></div></section>
    <p class="muted" style="font-size:12px">Skip this step to keep the game model.</p>`;
}
function testBody() {
  const n = nDirty(), last = S.runs[0], s = S.settings, ok = s && s.server.ok && s.battleserver.ok, d = S.u.data;
  const where = d.kind === "building" ? (d.build_by ? "Built by " + sname(d.build_by.unit) + ", button " + d.build_by.cell : "Place it on a map in WorldBuilder")
    : d.build_at ? facOf(d.faction).name + ": " + bname(bare(d.build_at.building)) + ", " + cellLabel(d.build_at.slot) : "Changed everywhere it appears";
  return `<section class="panel checklist">
    <div class="ck">${n ? ic("i-alert", "color:var(--dirty)") : ic("i-check", "color:var(--ok)")}<span class="txt">${n ? plural(n, "unsaved change") : "All changes saved"}<small>${n ? "Test in game saves them first." : "in " + esc(bare(d.squad.file))}</small></span></div>
    <div class="ck">${ok ? ic("i-check", "color:var(--ok)") : ic("i-alert", "color:var(--danger)")}<span class="txt">${ok ? "Private server and BattleServer set" : "Private server and BattleServer folders needed"}<small>Test in game starts them, then the game.</small></span><button class="btn sm" data-act="settings">Settings</button></div>
    <div class="ck">${ic("i-info", "color:var(--muted)")}<span class="txt">Close Company of Heroes 2 and WorldBuilder<small>A build cannot run while they are open.</small></span></div>
    <div class="ck">${ic("i-flag", "color:var(--brass-2)")}<span class="txt">Where to find it in the game<small>${esc(where)}</small></span></div>
  </section>
  ${last ? `<div class="side-h" style="padding:18px 0 8px">Last result</div><section class="panel run ${last.kind}" style="border-radius:var(--r3)">${runHtml(last)}</section>` : ""}
  <p style="margin-top:16px" class="muted">Happy with it? <button class="link" data-pipe="launcher">Play with a friend</button> packs the mod for others. <button class="link" data-act="build-only">Build only</button> makes the mod without starting the game.</p>`;
}

/* ---------- finished unit: maintainer view ---------- */
function blocksFor() {
  const d = S.u.data;
  if (d.kind === "building") return [["cost", "Cost", "i-coin"], ["combat", "Durability and garrison", "i-heart"], ["menu", "Build button", "i-house"], ["req", "Requirements", "i-lock"]];
  const b = [["squadcost", S.u.row.kind === "vehicle" ? "Cost" : "Squad and cost", "i-coin"], ["combat", "Combat", "i-heart"], ["weapons", "Weapons", "i-target"]];
  b.push(...topicsOf().map((x) => [x.id, x.title, TOPIC_ICONS[x.id] || "i-list"]));
  b.push(["abilities", "Abilities", "i-spark"]);
  if (d.mode === "new") b.push(["menu", "Build menu", "i-house"], ["model", "Model", "i-cube"]);
  b.push(["req", "Requirements", "i-lock"]);
  return b;
}
const BLOCK_GROUPS = { squadcost: ["squad", "cost"], cost: ["cost"], combat: ["durability", "movement", "garrison"] };
const blockRows = (id) => id === "weapons" ? wgroups().flatMap((g) => mainRows("w:" + g.weapon)) : BLOCK_GROUPS[id] ? ["squad", "entity"].flatMap((p) => mainRows(p, BLOCK_GROUPS[id]))
  : topicOf(id) ? topicOf(id).sections.flatMap(topicRows) : [];
/* ---------- veterancy, criticals, AI (editor\topics.py picks the fields; they save like any other field) ---------- */
const TOPIC_ICONS = { veterancy: "i-spark", criticals: "i-engine", behaviour: "i-flag" };
const topicsOf = () => (S.u && S.u.data.topics) || [];
const topicOf = (id) => topicsOf().find((x) => x.id === id) || null;
const topicRows = (s) => s.rows.map((r) => ({ pid: r.part, m: [r.path, "topic", r.label, r.hint, r.unit], f: field(r.part, r.path), f2: null })).filter((r) => r.f);
const kvT = (r) => { const v = shown(r.pid, r.f); return kv(esc(r.m[2]), esc(isNum(r.f) ? fmtN(Number(v)) : fmtV(r.f, v)), r.m[4], dirtyF(r.pid, r.f) ? "dirty" : ownF(r.pid, r.f) ? "own" : "", ownF(r.pid, r.f) ? "game " + esc(fmtV(r.f, r.f.stock)) : "= game"); };
function topicSummary(t) {
  const secs = t.sections.map((s) => [s, topicRows(s)]);
  if (t.id === "behaviour") return `<div class="kvs">${secs.flatMap(([, rs]) => rs).map(kvT).join("")}</div>`;
  return `<div class="kvs">${secs.map(([s, rs]) => { const n = rs.filter((r) => ownF(r.pid, r.f)).length, d = rs.some((r) => dirtyF(r.pid, r.f));
    const first = t.id === "veterancy" && rs[0] && rs[0].m[2] === "Experience needed" ? fmtN(numOf(rs[0].pid, rs[0].f)) + " xp, " : "";
    return kv(esc(s.title), first + plural(Math.max(rs.length - (first ? 1 : 0), 0), "effect"), "", d ? "dirty" : n ? "own" : "", n ? n + " changed" : "= game"); }).join("")}</div>`;
}
const topicBody = (t) => (t.note ? `<p class="muted" style="font-size:12px;margin:0;padding:10px 14px 0">${esc(t.note)}</p>` : "")
  + t.sections.map((s) => (s.title ? `<div class="subh">${esc(s.title)}</div>` : "") + topicRows(s).map(srow).join("")
    + (s.note ? `<div class="card-f">${ic("i-info")}<span>${esc(s.note)}</span></div>` : "")).join("");
/* ---------- abilities block (editor\abilities.py unit_abilities; spec 16.3) ---------- */
function uabLoad(force) {
  const key = S.u.key;
  if (!force && S.u.ab && S.u.ab.key === key) return;
  S.u.ab = { key, data: null, err: null, busy: false, pick: false, q: "", on: "squad", every: false };
  if (!S.ab.list) loadAbilities().then(() => { if (S.view === "unit") renderMain(); });
  api("unit_abilities", { key }).then((d) => { if (!S.u || !S.u.ab || S.u.ab.key !== key) return; S.u.ab.data = d; renderMain(); },
    (e) => { if (!S.u || !S.u.ab || S.u.ab.key !== key) return; S.u.ab.err = msgText(e); renderMain(); });
}
const uabEdit = () => S.u.data.mode === "new";
const uabRows = (d) => [...(d.squad || []), ...(d.soldier || [])];
function uabBadge() {
  const A = S.u.ab, d = A && A.data;
  if (!d) return "";
  const n = uabRows(d).filter((r) => r.added || r.own).length + d.drops.length;
  return n ? `<span class="badge changed">${n} changed</span>` : `<span class="badge stock">= game</span>`;
}
function uabSummary() {
  uabLoad();
  const A = S.u.ab, d = A.data;
  if (A.err) return `<div class="kvs"><div class="wsum muted">${esc(A.err)}</div></div>`;
  if (!d) return `<div class="kvs"><div class="wsum muted">Reading the abilities...</div></div>`;
  const names = (l) => l === null ? "none (no list)" : l.length ? l.map((r) => esc(r.title || pretty(r.name))).join(", ") : "none";
  return `<div class="kvs">${kv("Squad", names(d.squad), "", d.squad && d.squad.some((r) => r.added || r.own) ? "own" : "", "")}${kv(S.u.row.kind === "vehicle" ? "Vehicle" : "Soldier", names(d.soldier), "", d.soldier && d.soldier.some((r) => r.added || r.own) ? "own" : "", "")}
    ${d.drops.length ? kv("Taken off", d.drops.map((n) => esc(pretty(n))).join(", "), "", "own", "") : ""}</div>`;
}
function uabRow(r, edit) {
  const bits = r.missing ? "not found in the game files" : [AB_ACT[r.activation] || r.activation, abCost(r.cost), r.recharge ? fmtN(r.recharge) + " s recharge" : ""].filter(Boolean).map(esc).join(" &middot; ");
  const badge = r.added ? `<span class="badge custom">Added by you</span>` : r.own ? `<span class="badge changed">Own copy</span>` : `<span class="badge stock">Game</span>`;
  const btns = edit ? `${!r.own && !r.missing ? `<button class="btn sm ghost" data-uab-own="${esc(r.name)}" title="Copy it for this unit: own cost, timers and name">${ic("i-copy")}Make own copy</button>` : ""}<button class="btn sm ghost" data-uab-drop="${esc(r.name)}">Remove</button>` : "";
  return `<div class="wsum"><span class="wsum-ic">${ic("i-spark")}</span><span style="flex:1;min-width:0"><b>${esc(r.title || pretty(r.name))}</b><small class="muted" style="display:block;font-size:12px">${bits} &middot; <button class="link" data-uab-go="${esc(r.name)}">${esc(r.name)}</button></small></span>
    <span style="display:flex;gap:4px;flex-wrap:wrap;justify-content:flex-end;align-items:center">${badge}${btns}</span></div>`;
}
function uabPicker(d) {
  const A = S.u.ab, fac = S.u.data.faction || S.u.row.faction || "", q = A.q.trim().toLowerCase();
  if (!S.ab.list) return `<div class="wsum muted">Reading the abilities...</div>`;
  const have = new Set(((A.on === "squad" ? d.squad : d.soldier) || []).map((r) => r.name));
  const hit = (name, title) => !have.has(name.toLowerCase()) && (!q || name.toLowerCase().includes(q) || (title || "").toLowerCase().includes(q));
  const own = S.ab.list.own.filter((x) => hit(x.key, x.name)).map((x) => ({ name: x.key, title: x.name, sub: "your ability" }));
  const stock = S.ab.list.stock.filter((x) => (A.every || !fac || x.factions.includes(fac)) && (A.every || x.users) && hit(x.name, x.title))
    .map((x) => ({ name: x.name, title: x.title, sub: x.users ? plural(x.users, "unit") + " have it" : "no unit has it" }));
  const all = [...own, ...stock], shown = all.slice(0, 40);
  const soldierOk = d.soldier !== null && d.soldier_own;
  return `<div class="subh">Add an ability</div><div style="padding:10px 14px;display:flex;gap:10px;flex-wrap:wrap;align-items:center">
      <input class="input" id="uabq" placeholder="Search abilities" value="${esc(A.q)}" style="flex:1;min-width:180px">
      <select class="input" id="uab-on" style="width:auto"><option value="squad" ${A.on === "squad" ? "selected" : ""}>on the squad</option><option value="soldier" ${A.on === "soldier" ? "selected" : ""} ${soldierOk ? "" : "disabled"}>on the ${S.u.row.kind === "vehicle" ? "vehicle" : "soldier"}${soldierOk ? "" : " (needs its own copy)"}</option></select>
      <label style="display:flex;gap:6px;align-items:center;font-size:12px"><input type="checkbox" id="uab-every" ${A.every ? "checked" : ""}>other factions too</label>
      <button class="btn sm ghost" data-uab-pick="0">Close</button></div>
    ${shown.map((x) => `<div class="wsum"><span class="wsum-ic">${ic("i-spark")}</span><span style="flex:1;min-width:0"><b>${esc(x.title || pretty(x.name))}</b><small class="muted" style="display:block;font-size:12px">${esc(x.name)} &middot; ${esc(x.sub)}</small></span><button class="btn sm" data-uab-give="${esc(x.name)}" ${A.busy ? "disabled" : ""}>${ic("i-plus")}Add</button></div>`).join("")
      || `<div class="wsum muted">No ability matches.</div>`}
    ${all.length > shown.length ? `<div class="wsum muted">${all.length - shown.length} more: type to narrow it down.</div>` : ""}`;
}
function uabBody() {
  uabLoad();
  const A = S.u.ab, d = A.data, edit = uabEdit();
  if (A.err) return `<div style="padding:14px" class="muted">${esc(A.err)}</div>`;
  if (!d) return `<div style="padding:14px" class="muted">Reading the abilities...</div>`;
  const list = (l, title, none) => `<div class="subh">${title}</div>` + (l === null ? `<div class="wsum muted">${none}</div>` : l.length ? l.map((r) => uabRow(r, edit)).join("") : `<div class="wsum muted">No abilities.</div>`);
  const ent = S.u.row.kind === "vehicle" ? "Vehicle" : "Soldier";
  return (edit ? "" : `<p class="muted" style="font-size:12px;margin:0;padding:10px 14px 0">A game unit: its abilities are shared, so they are read-only here. Make a new unit from it to change them.</p>`)
    + list(d.squad, "Squad", "This squad has no ability list.")
    + list(d.soldier, ent + (d.soldier_bp ? ` <small class="muted">(${esc(d.soldier_bp)}${d.soldier_own ? ", own copy" : ", shared with the game"})</small>` : ""), "No " + ent.toLowerCase() + " ability list.")
    + (d.drops.length ? `<div class="subh">Taken off</div>` + d.drops.map((n) => `<div class="wsum"><span style="flex:1">${esc(pretty(n))} <small class="muted">${esc(n)}</small></span>${edit ? `<button class="btn sm ghost" data-uab-back="${esc(n)}">Put back</button>` : ""}</div>`).join("") : "")
    + (edit ? (A.pick ? uabPicker(d) : `<div style="padding:10px 14px"><button class="btn sm" data-uab-pick="1">${ic("i-plus")}Add an ability</button></div>`) : "")
    + `<div class="card-f">${ic("i-info")}<span>Cost, timers and name of an ability are on its own page (click its key). Changes here are saved at once.</span></div>`;
}
async function uabPost(route, body, done) {
  const A = S.u.ab;
  if (A.busy) return;
  A.busy = true; renderMain();
  try {
    const d = await api(route, null, { unit: S.u.key, etag: S.etags[S.u.data.squad.file], ...body });
    await reloadUnit();
    S.u.ab = { ...A, data: d, busy: false };
    S.ab.list = null; S.chk = null; loadAbilities().then(() => renderMain());
    toast("ok", done, "Saved in your mod.");
  } catch (e) { A.busy = false; toast("err", "Not changed", msgText(e)); }
  renderMain();
}
function uabOwnKey(ability) {
  const used = new Set(((S.ab.list && S.ab.list.own) || []).map((x) => x.key.toLowerCase()));
  let base = slug(S.u.key + " " + ability.replace(/_mp$/i, ""));
  if (base.length > 36) base = base.slice(0, 36).replace(/_[^_]*$/, "");     // cut at a word, not inside one
  let k = base, i = 2;
  while (used.has(k)) k = base + "_" + i++;
  return k;
}
const pct = (v, s) => s ? ` (${v > s ? "+" : ""}${Math.round((v - s) / s * 100)}%)` : "";
const kv = (k, v, unit, st, g) => `<div class="kv ${st}"><span class="k">${k}</span><span class="v">${v}${unit ? `<small>${unit}</small>` : ""}</span><span class="g">${g}</span></div>`;
function kvF(pid, path, label, byMen, unit) {
  const f = field(pid, path);
  if (!f) return "";
  const men = byMen ? field("squad", MEN) : null, n = men ? numOf("squad", men) : 1, ns = men ? men.stock : 1;
  const v = r2(numOf(pid, f) * n), s = r2(f.stock * ns);
  const st = dirtyF(pid, f) || (men && dirtyF("squad", men)) ? "dirty" : v !== s ? "own" : "";
  return kv(esc(label), fmtN(v), unit, st, v !== s ? "game " + fmtN(s) + pct(v, s) : "= game");
}
function summary(id) {
  const ep = S.u.data.entity ? "entity" : "squad", men = field("squad", MEN), per = men ? " (squad)" : "";
  if (id === "squadcost" || id === "cost") {
    const fu = field(ep, FUP), mu = field(ep, COST + "munition");
    return `<div class="kvs">${men ? kvF("squad", MEN, "Men per squad", false, "") : ""}${kvF(ep, MPP, "Manpower" + per, !!men, "MP")}${fu && (numOf(ep, fu) || fu.stock) ? kvF(ep, FUP, "Fuel" + per, !!men, "FU") : ""}
      ${mu && (numOf(ep, mu) || mu.stock) ? kvF(ep, COST + "munition", "Munitions" + per, !!men, "MU") : ""}${field(ep, POP) && (numOf(ep, field(ep, POP)) || field(ep, POP).stock) ? kvF(ep, POP, "Popcap" + per, !!men, "pop") : ""}${kvF(ep, BTP, "Build time" + per, !!men, "s")}</div>`;
  }
  if (id === "combat") return `<div class="kvs">${["squad", "entity"].flatMap((p) => mainRows(p, BLOCK_GROUPS.combat)).map((r) => kvF(r.pid, r.f.path, r.m[2] + (men && r.f.path === HPP ? " (each)" : ""), false, r.m[4])).join("") || `<div class="wsum muted">No health or speed fields.</div>`}</div>`;
  if (id === "weapons") {
    const gs = wgroups();
    if (!gs.length) return `<div class="kvs"><div class="wsum muted">No weapons.</div></div>`;
    if (S.u.data.mode !== "new") return `<div class="kvs"><div class="wsum muted">${gs.map((g) => esc(wTitle(g))).join(", ")}: game weapons are shared, so they are read-only. Make a new unit to change them.</div></div>`;
    return gs.map((g) => { const pid = "w:" + g.weapon, dm = field(pid, "weapon_bag.damage.min"), dx = field(pid, "weapon_bag.damage.max"), rg = field(pid, "weapon_bag.range.max"), cd = field(pid, "weapon_bag.cooldown.duration.min"), cx = field(pid, "weapon_bag.cooldown.duration.max");
      const own = mainRows(pid).some((r) => ownF(pid, r.f) || (r.f2 && ownF(pid, r.f2))), dt = nDirty((p) => p === pid);
      const sl = S.u.sl[g.weapon], look = sl && !sl.error && (sl.look || sl.slots.some((x) => x.pick) || (sl.model && sl.model.current));
      const bits = [dm && dx ? `<span style="${own ? "color:var(--own);font-weight:700" : ""}">${fmtN(numOf(pid, dm))}-${fmtN(numOf(pid, dx))} dmg</span>` : "", rg ? fmtN(numOf(pid, rg)) + " m" : "", cd && cx ? `${fmtN(numOf(pid, cd))}-${fmtN(numOf(pid, cx))} s between shots` : ""].filter(Boolean).join(" &middot; ");
      return `<div class="wsum"><span class="wsum-ic"><svg><use href="#${S.u.row.kind === "soldier" ? "art-rifle" : "art-smg"}"/></svg></span>
        <span style="flex:1;min-width:0"><b>${esc(wTitle(g))}</b><small class="muted" style="display:block;font-size:12px">${bits || esc(wSource(g))}</small></span>
        <span style="display:flex;gap:4px;flex-wrap:wrap;justify-content:flex-end">${g.copy ? `<span class="badge changed">Own copy</span>` : `<span class="badge stock">Game weapon</span>`}${look ? `<span class="badge custom">Sound / look</span>` : ""}${dt ? `<span class="badge dirty">Unsaved</span>` : ""}</span></div>`; }).join("");
  }
  if (id === "menu") {
    const d = S.u.data;
    if (d.kind === "building") return d.build_by ? `<div class="kvs">${kv("Built by", esc(sname(d.build_by.unit)), "", "", "")}${kv("Button", (d.build_by.menu ? esc(d.build_by.menu) + ", " : "") + "row " + String(d.build_by.cell)[0] + " column " + String(d.build_by.cell)[1], "", "", "")}</div><p class="muted" style="font-size:12px;margin:0;padding:0 14px 12px">Set when the building was made.</p>`
      : `<div class="kvs"><div class="wsum muted">${d.faction ? "No unit builds it yet (build_by in its file)." : "A map building: place it on a map in WorldBuilder. Its model and paint come from Blender."}</div></div>`;
    return d.build_at ? `<div class="kvs">${kv("Building", esc(bname(bare(d.build_at.building))), "", "", "")}${kv("Cell", cellLabel(d.build_at.slot), "", "", "of the build menu")}</div><p class="muted" style="font-size:12px;margin:0;padding:0 14px 12px">Set when the unit was made. Moving it is not in the editor yet.</p>`
      : `<div class="kvs"><div class="wsum muted">Not in a build menu.</div></div>`;
  }
  if (id === "req") { rqLoad(S.u.key); return rqSummary(); }
  if (topicOf(id)) return topicSummary(topicOf(id));
  if (id === "abilities") return uabSummary();
  if (id === "model") return S.u.data.blender_asset
    ? `<div class="model-now" style="border-top:0"><div class="thumb">${ic("i-cube")}</div><div style="flex:1;min-width:0"><b>Own model from Blender</b><div class="muted" style="font-size:12px">Asset ${esc(S.u.data.blender_asset)}</div></div><button class="btn sm" data-act="model-open">${ic("i-cube")}Open in Blender</button></div>`
    : `<div class="model-now" style="border-top:0"><div class="thumb">${ic("i-cube")}</div><div style="flex:1;min-width:0"><b>Game model</b><div class="muted" style="font-size:12px">Same look as ${esc(baseName(S.u.key))}. Edit shows how to make one in Blender.</div></div></div>`;
  return "";
}
function block([id, title, icn]) {
  const open = S.open === id, rows = blockRows(id);
  const nOwn = rows.filter((r) => ownF(r.pid, r.f) || (r.f2 && ownF(r.pid, r.f2))).length, nD = rows.filter((r) => dirtyF(r.pid, r.f) || (r.f2 && dirtyF(r.pid, r.f2))).length;
  const canEdit = id !== "menu" && !(id === "weapons" && (S.u.data.mode !== "new" || !wgroups().length)) && !(id === "req" && gameLocked());
  const st = id === "abilities" ? uabBadge() : id === "req" ? (S.rq.key === S.u.key && S.rq.dirty ? `<span class="badge dirty">Unsaved</span>` : S.rq.key === S.u.key && S.rq.data && S.rq.data.own ? `<span class="badge changed">Own</span>` : "")
    : nD ?`<span class="badge dirty">${nD} unsaved</span>` : nOwn ? `<span class="badge changed">${nOwn} changed</span>` : rows.length ? `<span class="badge stock">= game</span>` : "";
  let body;
  if (!open) body = summary(id);
  else if (id === "weapons") body = `<div style="padding:14px">${weaponsBody()}</div>`;
  else if (id === "model") body = `<div style="padding:14px">${modelBody()}</div>`;
  else if (id === "req") { rqLoad(S.u.key); body = rqBody(false); }
  else if (topicOf(id)) body = topicBody(topicOf(id));
  else if (id === "abilities") body = uabBody();
  else body = BLOCK_GROUPS[id].map((g) => { const rs = ["squad", "entity"].flatMap((p) => mainRows(p, [g])); return rs.length ? `<div class="subh">${GROUPS[g][0]}</div>` + rs.map(srow).join("") : ""; }).join("")
    + (id === "squadcost" && costLine() ? `<div class="card-f">${ic("i-info")}<span>${costLine()}</span></div>` : "");
  return `<section class="panel block ${open ? "open" : ""}" id="blk-${id}"><div class="panel-h"><span class="gic">${ic(icn)}</span><div><h3>${title}</h3></div>
    <span class="right">${st}${canEdit ? `<button class="btn sm ${open ? "" : "ghost"}" data-open="${id}">${open ? "Done" : ic("i-brush", "width:13px") + "Edit"}</button>` : ""}</span></div>${body}</section>`;
}
function finishedView() {
  const blocks = blocksFor(), d = S.u.data;
  if (S.open && !blocks.find((b) => b[0] === S.open)) S.open = null;
  const tested = (S.states[S.u.key] || {}).tested;
  const ordered = S.open ? [...blocks.filter((b) => b[0] === S.open), ...blocks.filter((b) => b[0] !== S.open)] : blocks;
  const line = d.mode === "new"
    ? `<div class="ovline">${ic("i-check", "color:var(--ok)")}<span><b style="color:var(--fg)">${d.kind === "building" ? "Your building." : "Finished."}</b> ${tested ? "Last tested in game " + esc(when(tested)) + ". " : ""}Change a few numbers, save, test.</span><span class="grow"></span>${d.kind === "building" ? "" : `<button class="link" data-act="guide">Walk through the steps again</button>`}</div>`
    : d.mode === "stock" ? sharedBanner() : `<div class="banner warn">${ic("i-alert")}<div><b>This is the game unit itself.</b><p>Your first saved change adds it to your mod and changes it in every match with your mod. For a separate unit, make a new unit from it instead.${gameLocked() ? " Its fields stay locked until you choose to change the game unit itself." : ""}</p></div><div class="acts"><button class="btn primary" data-act="new-from-cur">${ic("i-copy")}Make a new unit from it</button>${gameLocked() ? `<button class="btn" data-act="unlock-game">Change the game unit itself</button>` : ""}</div></div>`;
  return uheadHtml() + `<div class="content solo"><div class="scroll" id="scroll"><div class="page" style="max-width:1120px">
    ${line}
    <div class="blocks">${ordered.map(block).join("")}</div>
    ${S.open ? "" : advanced(unitParts())}
  </div></div>${actionBar()}</div>`;
}

/* ---------- action bar: one green button ---------- */
const bar = (l, m, r, dirty) => `<div class="actionbar ${dirty ? "dirty" : ""}">${l}<span class="grow"></span>${m}${r}</div>`;
function actionBar() {
  const d = S.draft;
  if (d) {
    if (S.step === "base") return bar("", "", `<button class="btn ghost" data-act="cancel-draft">Cancel</button><button class="btn primary" data-act="go" data-to="name">Next: Name and build menu ${ic("i-right")}</button>`);
    const why = draftWhy();
    return bar(`<span class="state">${ic("i-info")}Nothing is made until you press Create.</span>`, why ? `<span class="detail">${esc(why)}</span>` : "",
      `<button class="btn ghost" data-act="cancel-draft">Cancel</button><button class="btn primary" data-act="create" ${why || S.busy ? "disabled" : ""}>Create unit, next: Stats ${ic("i-right")}</button>`);
  }
  const n = nDirty(), bad = firstBad(), dis = bad || S.saving || S.busy ? "disabled" : "";
  const why = bad ? `<span class="why">${ic("i-alert", "width:14px;vertical-align:-2px")} ${esc(bad.label)}: ${esc(bad.err)}</span>` : "";
  const left = n ? `<span class="state"><span class="unsaved-dot"></span>${plural(n, "unsaved change")}</span><span class="detail">Ctrl+S</span>`
    : `<span class="state">${ic("i-check", "color:var(--ok)")}All changes saved</span><span class="detail">in ${esc(bare(S.u.data.squad.file))}</span>`;
  if (!showsSteps()) {
    if (n) return bar(left, why, `<button class="btn ghost" data-act="discard">Discard</button><button class="btn" data-act="test" ${dis}>Save and test in game</button><button class="btn primary" data-act="save" ${dis}>${ic("i-check")}${S.saving ? "Saving..." : "Save"}</button>`, true);
    return bar(left, "", `<button class="btn ghost" data-act="build-only" ${S.busy ? "disabled" : ""}>Build only</button><button class="btn primary" data-act="test" ${S.busy ? "disabled" : ""}>${ic("i-play", "fill:currentColor;stroke:none")}Test in game</button>`);
  }
  const nx = nextOf(S.step);
  let primary;
  if (S.step === "test") primary = `<button class="btn primary big" data-act="test" ${dis}>${ic("i-play", "fill:currentColor;stroke:none")}${n ? "Save and test in game" : "Test in game"}</button>`;
  else if (n) primary = `<button class="btn primary" data-act="save-next" ${dis}>Save and go to ${stepLabel(nx)} ${ic("i-right")}</button>`;
  else primary = `<button class="btn primary" data-act="go" data-to="${nx}">Next: ${stepLabel(nx)} ${ic("i-right")}</button>`;
  const sec = n ? `<button class="btn ghost" data-act="discard">Discard</button>${S.step !== "test" ? `<button class="btn" data-act="save" ${dis}>Save</button>` : ""}` : "";
  return bar(left, why, sec + primary, n);
}

