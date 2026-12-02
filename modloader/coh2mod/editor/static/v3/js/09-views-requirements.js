"use strict";
/* ---------- requirements (editor expansion spec 11.2, Phase 3e; gate G-B passed in game 2026-10-27) ---------- */
// draft tree: root = {k: "all", kids}; group {k: all|any|not, kids}; leaf {k, v, count}. The gating list is AND,
// so the root is always "all"; one root item is written as that item alone.
const RQ_LEAF = [["upgrade", "Player upgrade (research)"], ["squad_upgrade", "Squad upgrade"], ["entity_upgrade", "Unit upgrade"], ["building", "Building"], ["race", "Faction"], ["veterancy", "Veterancy rank"]];
const RQ_GROUP = [["all", "All of"], ["any", "One of"], ["not", "Not"]];
const RQ_RACES = [["soviet", "Soviets"], ["german", "Wehrmacht"], ["aef", "US Forces"], ["british", "British"], ["west_german", "Oberkommando West"]];
const isGrp = (n) => ["all", "any", "not"].includes(n.k);
function rqFrom(n) {
  const k = Object.keys(n).find((x) => x !== "count");
  if (k === "all" || k === "any") return { k, kids: n[k].map(rqFrom) };
  if (k === "not") return { k, kids: [rqFrom(n.not)] };
  return { k, v: n[k], count: n.count || 1 };
}
function rqDraft(own) {
  if (!own) return null;
  const tree = Object.fromEntries(Object.entries(own).filter(([k]) => k !== "show" && k !== "keep_stock"));
  const root = "all" in tree ? rqFrom(tree) : { k: "all", kids: [rqFrom(tree)] };
  return { root, show: own.show || "greyed", keep: own.keep_stock !== false };
}
function rqTo(n) {
  if (n.k === "all" || n.k === "any") return { [n.k]: n.kids.map(rqTo) };
  if (n.k === "not") return { not: rqTo(n.kids[0]) };
  if (n.k === "veterancy") return { veterancy: +n.v };
  return n.k === "building" && +n.count > 1 ? { building: n.v, count: +n.count } : { [n.k]: n.v };
}
function rqOwn(d) {
  if (!d || !d.root.kids.length) return null;
  const out = d.root.kids.length === 1 ? rqTo(d.root.kids[0]) : rqTo(d.root);
  out.show = d.show; out.keep_stock = d.keep;
  return out;
}
const rqNode = (path) => path.split(".").slice(1).reduce((n, i) => n.kids[+i], S.rq.draft.root);
function rqLoad(key) {
  if (S.rq.key === key) return;
  S.rq = { key, data: null, draft: null, dirty: false, busy: false, err: null };
  S.owners = {};
  ensureNames();
  api("requires", { key }).then((d) => { if (S.rq.key !== key) return; S.rq.data = d; S.rq.draft = rqDraft(d.own); renderMain(); },
    (e) => { if (S.rq.key !== key) return; S.rq.err = msgText(e); renderMain(); });
}
function ensureNames() {
  if (S.names !== null) return;
  S.names = false;
  api("tech_names").then((n) => { S.names = n; renderMain(); }, () => { S.names = { upgrades: [], buildings: [] }; });
}
const rqMine = (u) => u.owner === "new" ? " (yours)" : u.owner === "changed" ? " (changed by your mod)" : "";
const rqDatalists = () => S.names ? `<datalist id="rq-up">${S.names.upgrades.map((u) => `<option value="${esc(u.name)}">${esc(u.title || "")}${rqMine(u)}</option>`).join("")}</datalist>
  <datalist id="rq-bld">${S.names.buildings.map((u) => `<option value="${esc(u.name)}">${esc(u.title || "")}${rqMine(u)}</option>`).join("")}</datalist>` : "";
function rqLine(n, path) {
  const kinds = path === "r" ? [] : [...RQ_LEAF, ...RQ_GROUP];
  const sel = `<select class="input rq-k" data-rqk="${path}">${kinds.map(([k, t]) => `<option value="${k}" ${n.k === k ? "selected" : ""}>${t}</option>`).join("")}</select>`;
  const del = `<button class="btn sm ghost icon" data-rq="del" data-path="${path}" title="Remove">${ic("i-x")}</button>`;
  if (isGrp(n)) {
    const what = path === "r" ? "<b>Needs all of these</b>" : sel + `<span class="muted">${n.k === "all" ? "every one below" : n.k === "any" ? "at least one below" : "locked while the one below is met"}</span>`;
    const adds = n.k === "not" && n.kids.length ? "" : `<button class="btn sm ghost" data-rq="add" data-path="${path}">${ic("i-plus", "width:13px")}Requirement</button><button class="btn sm ghost" data-rq="addg" data-path="${path}">${ic("i-plus", "width:13px")}Group</button>`;
    return `<div class="rq-grp"><div class="rq-line">${what}<span class="grow"></span>${adds}${path === "r" ? "" : del}</div>
      <div class="rq-kids">${n.kids.map((c, i) => rqLine(c, path + "." + i)).join("") || `<p class="muted" style="margin:4px 0">Empty: add a requirement.</p>`}</div></div>`;
  }
  let val;
  if (n.k === "race") val = `<select class="input" data-rqv="${path}">${RQ_RACES.map(([k, t]) => `<option value="${k}" ${n.v === k ? "selected" : ""}>${t}</option>`).join("")}</select>`;
  else if (n.k === "veterancy") val = `<input class="input" type="number" min="1" max="5" style="width:80px" data-rqv="${path}" value="${esc(n.v)}">`;
  else val = `<input class="input mono" id="rqv-${path}" style="flex:1;min-width:180px" list="${n.k === "building" ? "rq-bld" : "rq-up"}" placeholder="${n.k === "building" ? "building key, like barracks_mp" : "upgrade key, like mobilize_reserves_mp"}" data-rqv="${path}" value="${esc(n.v)}">`;
  const cnt = n.k === "building" ? `<label class="muted" style="font-size:12px">count <input class="input" type="number" min="1" style="width:64px" data-rqc="${path}" value="${esc(n.count)}"></label>` : "";
  return `<div class="rq-line">${sel}${val}${cnt}${del}</div>${rqWarn(n, path)}`;
}
// A player requirement only counts player upgrades, a squad / unit one only the unit's own: the same rule the build
// warns about (parts/requires.py _check), shown at the pick so nobody has to read the build log.
const RQ_UPK = ["upgrade", "squad_upgrade", "entity_upgrade"];
function rqWarn(n, path) {
  const o = RQ_UPK.includes(n.k) && S.owners[String(n.v || "").toLowerCase()];
  if (!o || (o === "player") === (n.k === "upgrade")) return "";
  const fix = o === "player" ? "upgrade" : "squad_upgrade", label = RQ_LEAF.find((x) => x[0] === fix)[1];
  return `<div class="rq-warn">${ic("i-alert", "width:13px")}<span>${esc(n.v)} is ${o === "player" ? "a player upgrade (bought once for the army)" : "bought for one squad or unit"}, so this check never sees it.</span><button class="btn sm" data-rq="fix" data-path="${path}" data-fix="${fix}">Use ${esc(label)}</button></div>`;
}
function rqOwners() {
  const want = new Set();
  const walk = (n) => { if (isGrp(n)) n.kids.forEach(walk); else if (RQ_UPK.includes(n.k) && String(n.v || "").trim()) want.add(String(n.v).trim().toLowerCase()); };
  if (S.rq.draft) walk(S.rq.draft.root);
  const ask = [...want].filter((x) => !(x in S.owners));
  if (!ask.length) return;
  ask.forEach((x) => { S.owners[x] = null; });
  const key = S.rq.key;
  api("upgrade_owners", { names: ask.join("|") }).then((o) => { Object.assign(S.owners, o); if (S.rq.key === key) renderMain(); },
    () => ask.forEach((x) => { S.owners[x] = ""; }));
}
function rqBody(locked) {
  const R = S.rq;
  if (R.err) return `<p class="muted" style="padding:12px">${esc(R.err)}</p>`;
  if (!R.data) return `<p class="muted" style="padding:12px">${ic("i-spin")} Reading the requirements...</p>`;
  const stock = R.data.stock.length ? `<div class="subh">From the game version (${R.draft && !R.draft.keep ? "dropped: your setting above" : "kept"})</div><div class="rq-stock">${R.data.stock.map((s) => `<div class="${R.draft && !R.draft.keep ? "gone" : ""}">${ic(s.hidden ? "i-lock" : "i-info", "width:13px")}<span>${esc(s.text)}</span>${s.hidden ? `<small class="muted">hidden until met</small>` : ""}${s.names.map((x) => `<button class="chip lnk" data-links="${esc(x)}">${esc(x)}</button>`).join("")}</div>`).join("")}</div>`
    : `<p class="muted" style="padding:0 14px">The game version has no requirements.</p>`;
  if (locked) return stock;
  const d = R.draft;
  rqOwners();
  const own = !d ? `<div class="rq-empty"><span class="muted">No requirements of your own.</span><button class="btn sm" data-rq="start">${ic("i-plus", "width:13px")}Add a requirement</button></div>`
    : `${rqLine(d.root, "r")}<div class="rq-opts"><label>Until met, the button is <select class="input" id="rq-show"><option value="greyed" ${d.show === "greyed" ? "selected" : ""}>shown greyed out</option><option value="hidden" ${d.show === "hidden" ? "selected" : ""}>hidden</option></select></label>
      ${R.data.stock.length ? `<label><input type="checkbox" id="rq-keep" ${d.keep ? "checked" : ""}> Keep the game's requirements too</label>` : ""}</div>`;
  const foot = R.dirty || R.busy ? `<div class="rq-foot"><span class="state"><span class="unsaved-dot"></span>Requirements not saved</span><span class="grow"></span><button class="btn ghost" data-rq="undo">Undo</button><button class="btn primary" data-rq="save" ${R.busy ? "disabled" : ""}>${ic("i-check")}${R.busy ? "Saving..." : "Save requirements"}</button></div>` : "";
  return `${rqDatalists()}<div class="subh">Your requirements</div><div class="rq">${own}</div>${stock}${foot}`;
}
const rqSummary = () => { const R = S.rq; if (!R.data) return `<div class="kvs"><div class="wsum muted">${R.err ? esc(R.err) : ic("i-spin") + " Reading..."}</div></div>`;
  const own = R.data.own ? `Yours: ${esc(rqText(rqDraft(R.data.own).root))}${R.data.own.show === "hidden" ? " (hidden until met)" : ""}` : "None of your own";
  return `<div class="kvs"><div class="wsum">${own}<small class="muted" style="display:block">${R.data.stock.length ? plural(R.data.stock.length, "game requirement") + (R.data.own && R.data.own.keep_stock === false ? ", dropped" : ", kept") : "No game requirements"}</small></div></div>`; };
function rqText(n, inner) {
  if (n.k === "all" || n.k === "any") { const t = n.kids.map((c) => rqText(c, true)).join(n.k === "all" ? " and " : " or "); return inner && n.kids.length > 1 ? "(" + t + ")" : t; }
  if (n.k === "not") return "not " + rqText(n.kids[0], true);
  return (RQ_LEAF.find((x) => x[0] === n.k) || [, n.k])[1].replace(/ \(.*\)$/, "").toLowerCase() + " " + n.v + (n.k === "building" && n.count > 1 ? " x" + n.count : "");
}
function rqAct(a, path, fix) {
  const R = S.rq;
  if (a === "start") { R.draft = { root: { k: "all", kids: [{ k: "upgrade", v: "", count: 1 }] }, show: "greyed", keep: true }; R.dirty = true; }
  else if (a === "add") rqNode(path).kids.push({ k: "upgrade", v: "", count: 1 });
  else if (a === "addg") rqNode(path).kids.push({ k: "any", kids: [] });
  else if (a === "del") { const i = path.split("."), last = +i.pop(); rqNode(i.join(".")).kids.splice(last, 1); }
  else if (a === "fix") rqNode(path).k = fix;
  else if (a === "undo") { R.draft = rqDraft(R.data.own); R.dirty = false; renderMain(); return; }
  else if (a === "save") { rqSave(); return; }
  R.dirty = true;
  renderMain();
}
function rqWhy() {
  const bad = [];
  const walk = (n) => { if (isGrp(n)) { if (n !== S.rq.draft.root && !n.kids.length) bad.push("an empty group"); n.kids.forEach(walk); } else if (!String(n.v ?? "").trim()) bad.push("a requirement without a name"); };
  if (S.rq.draft) walk(S.rq.draft.root);
  return bad[0];
}
async function rqSave() {
  const R = S.rq, why = rqWhy();
  if (why) { toast("err", "Requirements not saved", "Fill in or remove " + why + "."); return; }
  const file = R.data.file, etag = S.view === "unit" && S.etags && file in S.etags ? S.etags[file] : R.data.etag;
  R.busy = true; renderMain();
  try {
    R.data = await api("save_requires", null, { key: R.key, requires: rqOwn(R.draft), etag });
    R.draft = rqDraft(R.data.own); R.dirty = false;
    toast("ok", "Requirements saved", "in " + bare(file) + ". Test in game to see them.");
    S.chk = null;
    if (S.view === "unit" && S.u) { await reloadUnit(); refreshLists(); }
    if (S.view === "upgrades" && S.up.sel) await openUp(S.up.sel, true);
    if (S.view === "abilities" && S.ab.sel) await openAb(S.ab.sel, true);
  } catch (e) { toast("err", "Requirements not saved", msgText(e)); }
  finally { R.busy = false; renderAll(); }
}

/* ---------- upgrades view (spec 11.2) ---------- */
const UP_RES = [["manpower", "Manpower", "MP"], ["fuel", "Fuel", "FU"], ["munition", "Munitions", "MU"], ["command", "Command points", "CP"]];
function upgradesView() {
  const U = S.up, q = U.q.trim().toLowerCase(), facs = [["", "All"], ...Object.entries(FACTIONS).map(([k, f]) => [k, f.short, f.name])];
  const hit = (u) => (!U.fac || u.faction === U.fac) && (!q || (u.title || u.name || "").toLowerCase().includes(q) || (u.name || u.key).toLowerCase().includes(q));
  let list;
  if (U.err) list = `<p class="muted">${esc(U.err)}</p>`;
  else if (!U.list) list = `<p class="muted">${ic("i-spin")} Reading the upgrades... The first time per game version this also reads how all game units, buildings and upgrades link: a few minutes, once.</p>`;
  else {
    const own = U.list.own.filter((u) => hit({ ...u, title: u.name, name: u.key })), stock = U.list.stock.filter((u) => (U.every || u.mp) && hit(u));
    const tile = (name, title, sub, on) => `<button class="tile ${on ? "on" : ""}" data-up="${esc(name)}" title="${esc(name)}"><span class="gic">${ic("i-bolt")}</span><span class="txt"><b>${esc(title || pretty(name))}</b><small>${sub}</small></span></button>`;
    list = (own.length ? `<div class="side-h" style="padding:0 0 6px">Your upgrades<span class="grow"></span>${own.length}</div><div class="tiles one">${own.map((u) => tile(u.key, u.name, u.pack ? "from pack " + esc(u.pack) : (u.mode === "new" ? "own, copy of " + esc(u.copy) : "changed game upgrade"), U.sel === u.key)).join("")}</div>` : "")
      + `<div class="side-h" style="padding:10px 0 6px">Game upgrades<span class="grow"></span>${stock.length}</div><div class="tiles one">${stock.slice(0, 300).map((u) => tile(u.name, u.title, `${u.faction ? dot(u.faction) + " " + esc(facOf(u.faction).short) + " &middot; " : ""}${esc(u.name)}`, U.sel === u.name)).join("") || `<p class="muted">No upgrade matches.</p>`}</div>`
      + (stock.length > 300 ? `<p class="muted" style="font-size:12px">First 300 shown: search to see the rest.</p>` : "");
  }
  return `<div class="bv"><div class="lib-left">
    <div class="lib-bar"><div><div class="h1" style="font-size:22px">Upgrades</div><div class="muted">Research, unlocks and squad upgrades: cost, where they are researched and what they need.</div></div>
      <div class="lib-row"><div class="search" style="width:220px">${ic("i-search")}<input class="input" id="upq" placeholder="Search" value="${esc(U.q)}"></div>
        <div class="facs">${facs.map(([k, t, n]) => `<button class="chip ${U.fac === k ? "on" : ""}" data-upfac="${k}" title="${esc(n || "All factions")}">${k ? dot(k) : ""}${t}</button>`).join("")}</div>
        <label class="muted" style="display:inline-flex;gap:6px;align-items:center;cursor:pointer;font-size:12px"><input type="checkbox" id="up-every" ${U.every ? "checked" : ""}>Also campaign and other upgrades</label></div></div>
    <div class="lib-list">${list}</div></div>
    <div class="scroll" id="scroll"><div class="page">${upPage()}</div></div></div>`;
}
const upEdited = () => Object.keys(S.up.ed).length > 0;
function upVal(p, path) {
  const e = S.up.ed;
  if (path === "name") return "name" in e ? e.name : p.name;
  if (path === "time") return "time" in e ? e.time : p.time ?? "";
  const r = path.split(".")[1];
  return e.cost && r in e.cost ? e.cost[r] : p.cost[r] ?? "";
}
function upPage() {
  const U = S.up;
  if (!U.sel) return `<div class="empty" style="margin:40px auto"><div class="big">${ic("i-bolt")}</div><h3>Pick an upgrade</h3><p>See what it costs, where it is researched and what it needs. Make your own from a game one.</p></div>`;
  if (U.perr) return `<div class="banner warn">${ic("i-alert")}<div><b>Could not read ${esc(U.sel)}</b><p>${esc(U.perr)}</p></div></div>`;
  const p = U.page;
  if (!p || p.key.toLowerCase() !== U.sel.toLowerCase()) return `<p class="muted">${ic("i-spin")} Reading the upgrade...</p>`;
  const badge = p.mode === "new" ? `<span class="badge new">Own</span>` : p.mode === "stock" ? `<span class="badge changed">Changed game upgrade</span>` : `<span class="badge stock">Game upgrade</span>`;
  const owner = p.owner === "player" ? "Bought once for the whole army (player upgrade)" : p.owner === "self" ? "Bought for one squad or unit (squad upgrade)" : p.owner ? "Owner " + esc(p.owner) : "";
  const nu = U.nu ? `<section class="panel"><div class="panel-h"><span class="gic">${ic("i-copy")}</span><div><h3>New upgrade from ${esc(p.name)}</h3><small>Same cost, effects and requirements until you change them</small></div></div>
      <div class="grid2" style="padding:14px"><div class="field"><span>In-game name</span><input class="input" id="nu-up-name" value="${esc(U.nu.name)}" placeholder="like Field Training"></div>
      <div class="field"><span>Key</span><input class="input mono" id="nu-up-key" value="${esc(U.nu.key)}" placeholder="made from the name"><small>a-z, 0-9, _ and -</small></div></div>
      <div class="rq-foot"><span class="grow"></span><button class="btn ghost" data-act="up-nu-cancel">Cancel</button><button class="btn primary" data-act="up-create" ${U.nu.key ? "" : "disabled"}>${ic("i-plus")}Create upgrade</button></div></section>` : "";
  const warn = p.mode !== "new" ? `<div class="banner warn">${ic("i-alert")}<div><b>This is the game upgrade itself.</b><p>A saved change here changes it in every match with your mod. For a separate upgrade (own name, own research button), make a new one from it.</p></div><div class="acts"><button class="btn primary" data-act="up-nu">${ic("i-copy")}Make a new upgrade from it</button></div></div>` : "";
  const num = (path, label, unit, game) => { const v = upVal(p, path), dirty = path === "time" ? "time" in U.ed : U.ed.cost && path.split(".")[1] in U.ed.cost;
    return `<div class="field"><span>${label}</span><input class="input ${dirty ? "dirty" : ""}" type="number" min="0" step="any" id="upf-${path}" data-upf="${path}" value="${esc(v)}" placeholder="game: ${fmtN(game)}"><small>${unit}${v !== "" && v !== null && +v !== +game ? ` &middot; game ${fmtN(game)}` : ""}</small></div>`; };
  const ra = "research_at" in U.ed ? U.ed.research_at : p.research_at;
  return `${rqDatalists()}<div class="ovhead"><div><div class="h1">${esc(p.name || pretty(p.key))}</div><div class="muted">${p.faction ? dot(p.faction) + " " + esc(facOf(p.faction).name) + " &middot; " : ""}<span class="mono">${esc(p.key)}</span> ${badge}${p.copy ? ` &middot; copy of ${esc(p.copy)}` : ""}</div><div class="muted" style="font-size:12px">${owner}</div></div><span class="grow"></span>
      ${p.mode === "new" ? `<button class="btn" data-act="up-nu">${ic("i-copy")}Copy it</button>` : ""}<button class="btn ghost" data-links="${esc(p.key)}">Links</button></div>
    ${warn}${nu}
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-coin")}</span><div><h3>Cost and research time</h3><small>Empty = the game value</small></div></div>
      <div style="padding:14px;display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:12px">
        ${p.can_name ? `<div class="field" style="grid-column:1/-1"><span>In-game name</span><input class="input ${"name" in U.ed ? "dirty" : ""}" id="upf-name" data-upf="name" value="${esc(upVal(p, "name"))}"></div>` : ""}
        ${UP_RES.map(([r, t, u]) => num("cost." + r, t, u, p.cost_stock[r])).join("")}${num("time", "Research time", "seconds", p.time_stock)}
        <small class="muted" style="grid-column:1/-1">The Command points cost is 0 on every game upgrade and is not what a commander ability asks for: set that on the ability in Commanders.</small></div></section>
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-house")}</span><div><h3>Research at</h3><small>Buildings that get a research button for it</small></div></div>
      <div style="padding:12px;display:flex;flex-direction:column;gap:10px">
        <div>${ra.length ? ra.map((b, i) => `<span class="chip">${esc(bname(b))} <small class="mono">${esc(b)}</small><button class="link" data-upra-del="${i}" title="Remove">${ic("i-x", "width:12px")}</button></span>`).join("") : `<span class="muted">No building of yours adds it.</span>`}</div>
        <div style="display:flex;gap:8px"><input class="input mono" style="flex:1" id="up-ra" list="rq-bld" placeholder="building key, like barracks_mp or one of yours"><button class="btn sm" data-act="up-ra-add">${ic("i-plus", "width:13px")}Add</button></div>
        <small class="muted">${p.owner && p.owner !== "player" ? "This is a squad upgrade: buildings research player upgrades. Squad upgrades show on the unit itself. " : ""}A game building added here gets the button in every match with your mod.</small>
        <div class="lrow"><span class="lk">As the game reads it</span><span class="lv">${p.researched_at.length ? p.researched_at.map(nodeChip).join("") : `<span class="muted">No building researches it${p.owner === "player" ? " (a commander, ability or the game mode may hand it out)" : ""}.</span>`}</span></div></div></section>
    ${upEdited() ? `<div class="rq-foot panel"><span class="state"><span class="unsaved-dot"></span>Unsaved changes</span><span class="grow"></span><button class="btn ghost" data-act="up-undo">Undo</button><button class="btn primary" data-act="up-save" ${U.busy ? "disabled" : ""}>${ic("i-check")}${U.busy ? "Saving..." : "Save"}</button></div>` : ""}
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-lock")}</span><div><h3>Requirements</h3><small>What a player needs before it can be bought</small></div></div>${S.rq.key === p.key ? rqBody(false) : ""}</section>`;
}
async function loadUpgrades() {
  S.up.err = null;
  try { S.up.list = await api("upgrades"); }
  catch (e) { S.up.err = msgText(e); S.up.list = { own: [], stock: [] }; }
  if (S.view === "upgrades") renderMain();
}
async function openUp(key, keepRq) {
  if (!keepRq && upEdited() && !(await ask("Drop the unsaved changes?", "Your unsaved changes to this upgrade are lost.", "Drop them"))) return;
  S.up.sel = key; S.up.perr = null; S.up.nu = null;
  if (!keepRq) S.up.ed = {};
  renderMain();
  try {
    const p = await api("upgrade", { key });
    S.up.page = p; S.up.sel = p.key;
    if (S.rq.key !== p.key || !S.rq.dirty) S.rq = { key: p.key, data: p.requires, draft: rqDraft(p.requires.own), dirty: false, busy: false, err: null };
    ensureNames();
  } catch (e) { S.up.perr = msgText(e); }
  if (S.view === "upgrades") renderMain();
}
async function upSave() {
  const U = S.up, p = U.page, e = U.ed, changes = {};
  const num = (v) => v === "" || v === null || v === undefined ? null : +v;
  if ("name" in e) changes.name = e.name.trim();
  if (e.cost) { changes.cost = {}; for (const [r] of UP_RES) { const v = r in e.cost ? e.cost[r] : p.cost[r]; if (num(v) !== null) changes.cost[r] = num(v); } }
  if ("time" in e) changes.time = num(e.time);
  if ("research_at" in e) changes.research_at = e.research_at;
  for (const v of [...Object.values(changes.cost || {}), changes.time]) if (v !== null && v !== undefined && (isNaN(v) || v < 0)) { toast("err", "Not saved", "Costs and time are numbers, 0 or more."); return; }
  U.busy = true; renderMain();
  try {
    U.page = await api("save_upgrade", null, { key: p.key, changes, etag: p.etag });
    U.ed = {};
    S.rq.data = U.page.requires; if (!S.rq.dirty) S.rq.draft = rqDraft(U.page.requires.own);
    toast("ok", "Saved", "in " + bare(U.page.file) + ".");
    S.chk = null; loadUpgrades();
  } catch (err) { toast("err", "Upgrade not saved", msgText(err)); }
  finally { U.busy = false; renderMain(); }
}
async function upCreate() {
  const U = S.up, nu = U.nu;
  try {
    const p = await api("new_upgrade", null, { copy: U.page.key, key: nu.key, name: nu.name.trim() });
    U.nu = null; U.ed = {};
    await loadUpgrades();
    await openUp(p.key, true);
    toast("ok", "Upgrade made", p.name + ": give it a research building and a cost, then test in game.");
  } catch (e) { toast("err", "Upgrade not made", msgText(e)); }
}

