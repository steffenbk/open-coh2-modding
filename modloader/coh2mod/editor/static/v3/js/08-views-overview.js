"use strict";
/* ===================== MAIN VIEWS ===================== */
function renderMain(opts = {}) {
  const keep = {};
  for (const s of ["#scroll", ".lib-list"]) { const n = $(s); if (n) keep[s] = n.scrollTop; }
  if (S.view === "home") $("#main").innerHTML = `<div class="scroll" id="scroll"><div class="page">${home()}</div></div>`;
  else if (S.view === "library") $("#main").innerHTML = library();
  else if (S.view === "check") $("#main").innerHTML = `<div class="scroll" id="scroll"><div class="page">${checkView()}</div></div>`;
  else if (S.view === "buildings") $("#main").innerHTML = buildingsView();
  else if (S.view === "upgrades") $("#main").innerHTML = upgradesView();
  else if (S.view === "abilities") $("#main").innerHTML = abilitiesView();
  else if (S.view === "commanders") $("#main").innerHTML = commandersView();
  else if (S.view === "tech") $("#main").innerHTML = techView();
  else if (S.view === "packs") $("#main").innerHTML = `<div class="scroll" id="scroll"><div class="page">${packsView()}</div></div>`;
  else if (S.view === "compare") $("#main").innerHTML = `<div class="scroll" id="scroll"><div class="page">${compareView()}</div></div>`;
  else if (S.view === "ingame") $("#main").innerHTML = `<div class="scroll" id="scroll"><div class="page">${ingameView()}</div></div>`;
  else if (S.view === "history") $("#main").innerHTML = `<div class="scroll" id="scroll"><div class="page">${historyView()}</div></div>`;
  else $("#main").innerHTML = unitView();
  if (!opts.top) for (const [s, t] of Object.entries(keep)) { const n = $(s); if (n) n.scrollTop = t; }
}
function renderAll(opts) { renderPipeline(); renderSide(); renderMain(opts); renderOutput(); renderStatus(); }
function renderBarOnly() { const b = $(".actionbar"); if (b && S.view === "unit") b.outerHTML = actionBar(); renderPipeline(); }

/* ---------- mod overview ---------- */
const COLS = [["name", "Unit"], ["state", "State"], ["men", "Men"], ["mp", "Cost"], ["hp", "Health"], ["speed", "Speed"], ["dmg", "Main weapon"], ["changed", "Changed"]];
function ovVals(r, i) {      // i = 0 saved, 1 game
  const g = (k) => r[k] ? r[k][i] : null, men = r.men ? r.men[i] : 1;
  return { men: r.men ? men : null, mp: g("mp") !== null ? r2(g("mp") * men) : null, fu: g("fu") ? r2(g("fu") * men) : 0, hp: g("hp"), speed: g("speed"),
    dmg: r.weapon && r.weapon.dmg ? r.weapon.dmg[i] : null, range: r.weapon && r.weapon.range ? r.weapon.range[i] : null };
}
function home() {
  const prog = S.mine.filter((u) => u.mode === "new" && u.kind !== "building" && isProgress(u.squad));
  const head = `<div class="ovhead"><div><div class="h1">Mod overview</div><div class="muted">Project ${esc(S.st ? S.st.mod_id : "")} &middot; ${plural(S.mine.length, "unit")}${prog.length ? " &middot; " + prog.length + " in progress" : ""} &middot; compare and balance them side by side</div></div><span class="grow"></span>
      <button class="btn" data-act="new">${ic("i-plus")}Make a new unit</button>
      <button class="btn ${S.mine.length ? "primary" : ""}" data-act="test">${ic("i-play", "fill:currentColor;stroke:none")}Test in game</button></div>`;
  if (!S.mine.length) return head + `<section class="panel empty"><div class="big">${ic("i-plus")}</div><h3>No units in this mod yet</h3><p>Pick a game unit in the library as the base of your first unit. You name it, give it a place in a build menu, change its stats and test it in game.</p><button class="btn primary" data-act="new">${ic("i-plus")}Make a new unit</button></section>`;
  const cards = prog.length ? `<div class="side-h" style="padding:0 0 8px">In progress</div><div class="ucards" style="margin-bottom:18px">${prog.map((u) => { const s = curStep(u.squad), i = STEPS.findIndex((x) => x[0] === s);
    return `<div class="panel ucard" style="cursor:default">${por(u, "s40")}<span class="txt"><b>${esc(u.name || u.squad)}</b><small>Step ${i + 1} of ${STEPS.length}: ${esc(stepLabel(s))}</small>${progDots(u.squad)}</span><button class="btn sm" data-own="${esc(u.squad)}">Continue ${ic("i-right", "width:13px")}</button></div>`; }).join("")}</div>` : "";
  if (!S.ov) return head + cards + `<section class="panel"><div class="empty"><p class="muted">${ic("i-spin")} Reading your units...</p></div></section>`;
  const rows = S.ov.filter((r) => !S.ovCat || catOf(r) === S.ovCat).map((r) => ({ r, v: ovVals(r, 0), s: ovVals(r, 1) }));
  const k = S.sort.col, d = S.sort.dir;
  const key = ({ r, v }) => k === "name" ? (r.name || r.key) : k === "state" ? stateRank(r) : k === "changed" ? r.changed || 0 : (v[k] ?? -1);
  rows.sort((a, b) => { const x = key(a), y = key(b); return (typeof x === "string" ? x.localeCompare(y) : x - y) * d; });
  const pctT = (v, s) => s ? `<small>${v > s ? "+" : ""}${Math.round((v - s) / s * 100)}% vs game</small>` : "";
  const num = (v, s, unit) => v === null || v === undefined ? `<td class="num muted">-</td>`
    : `<td class="num ${r2(v) !== r2(s) ? "chg" : ""}" title="${r2(v) !== r2(s) ? "Game value: " + fmtN(s) : "Same as the game unit"}">${fmtN(v)}${unit ? `<span class="u">${unit}</span>` : ""}${r2(v) !== r2(s) ? pctT(v, s) : ""}</td>`;
  const cats = ["", ...CATS.filter((c) => S.ov.some((r) => catOf(r) === c))];
  return head + cards + `<div class="lib-row" style="margin-bottom:10px">${cats.map((c) => `<button class="chip ${(S.ovCat || "") === c ? "on" : ""}" data-ovcat="${esc(c)}">${esc(c || "All")}</button>`).join("")}
      <span class="grow"></span><span class="muted" style="font-size:12px">Click a column to sort. <span style="color:var(--own);font-weight:700">Blue</span> = differs from the game unit it was copied from.</span></div>
    <section class="panel" style="overflow-x:auto"><table class="ov"><thead><tr>${COLS.map(([c, t]) => `<th data-sort="${c}" class="${["name", "state"].includes(c) ? "" : "num"} ${k === c ? "on" : ""}">${t}${k === c ? ic(d > 0 ? "i-up" : "i-down", "width:11px;height:11px;vertical-align:-1px;margin-left:3px") : ""}</th>`).join("")}<th></th></tr></thead>
      <tbody>${rows.map(({ r, v, s }) => `<tr data-own="${esc(r.key)}" title="Open ${esc(r.name || r.key)}">
        <td><div class="ovname">${por(r, "s28")}<span><b>${esc(r.name || r.key)}</b><small>${dot(r.faction)} ${esc(facOf(r.faction).short)} &middot; ${esc(catOf(r))}</small></span></div></td>
        <td>${stateBadge(r)}${r.error ? ` <span class="badge dirty" title="${esc(r.error)}">${ic("i-alert", "width:11px;height:11px")}Cannot read</span>` : ""}</td>${num(v.men, s.men)}
        ${v.mp === null ? `<td class="num muted">-</td>` : `<td class="num ${v.mp !== s.mp || v.fu !== s.fu ? "chg" : ""}" title="Squad total. Game: ${fmtN(s.mp)} MP${s.fu ? ", " + fmtN(s.fu) + " FU" : ""}">${fmtN(v.mp)}<span class="u">MP</span>${v.fu ? ` ${fmtN(v.fu)}<span class="u">FU</span>` : ""}${v.mp !== s.mp ? pctT(v.mp, s.mp) : ""}</td>`}
        ${num(v.hp, s.hp, v.men ? "each" : "")}${num(v.speed, s.speed, "m/s")}
        ${v.dmg === null ? `<td class="num muted">-</td>` : `<td class="num ${r2(v.dmg) !== r2(s.dmg) || r2(v.range) !== r2(s.range) ? "chg" : ""}" title="${esc(r.weapon.name)}. Game: ${fmtN(s.dmg)} damage, ${fmtN(s.range)} m">${fmtN(v.dmg)}<span class="u">dmg</span> ${fmtN(v.range)}<span class="u">m</span><small>${esc(pretty(r.weapon.name))}</small></td>`}
        <td class="num">${r.changed ? `<span class="badge changed">${r.changed}</span>` : `<span class="muted">-</span>`}${S.u && S.u.key === r.key && nDirty() ? ` <span class="badge dirty">${nDirty()} unsaved</span>` : ""}</td>
        <td class="go">${ic("i-right")}</td></tr>`).join("")}</tbody></table></section>
    <p class="muted" style="font-size:12px;margin-top:10px">Cost is per squad (men x cost per man). Health is per man for infantry. Main weapon = the first weapon: damage per hit (max) and max range. Saved values only.</p>`;
}
/* ---------- check mod (content graph + checks, Phase 1c) ---------- */
const chkCount = (level) => S.chk ? S.chk.issues.filter((i) => i.level === level).length : 0;
const KIND_WORD = { sbps: "squad", ebps: "entity", upgrade: "upgrade", abilities: "ability", commander: "commander", commander_ability: "commander ability", slot_item: "slot item", weapon: "weapon" };
const LINK_WORD = {   // [heading for links from it, heading for links to it]
  produces: ["Produces", "Produced by"], builds: ["Builds", "Built by"], researches: ["Researches", "Researched at"],
  requires: ["Needs", "Needed by"], "not requires": ["Needs NOT (locked while present)", "Locks out"],
  requires_any: ["Needs one of", "One way to unlock"], "not requires_any": ["Needs NOT one of", "Locks out (one of)"],
  checks: ["Some actions check", "Checked by actions of"], "not checks": ["Some actions check NOT", "Checked (NOT) by actions of"],
  limits: ["Caps how many of", "Capped by"], "not limits": ["Caps how many of", "Capped by"],
  uses: ["Uses", "Used by"] };
const OWNER_BADGE = { new: `<span class="badge new">Own</span>`, changed: `<span class="badge changed">Changed</span>`, missing: `<span class="badge dirty">Missing</span>`, stock: "" };
const nodeChip = (n) => `<button class="chip lnk ${n.owner === "missing" ? "bad" : ""}" data-links="${esc(n.name)}" title="${esc(n.name)} (${esc(KIND_WORD[n.kind] || n.kind || "not in the game")}${n.faction ? ", " + esc(n.faction) : ""}). Click: its links.">${esc(n.title || n.name)}${n.owner === "new" || n.owner === "changed" ? ` <small>${n.owner === "new" ? "own" : "changed"}</small>` : ""}</button>`;
function linkRows(o, dir, skip) {
  const groups = o[dir], keys = Object.keys(LINK_WORD).filter((k) => groups[k] && !(skip || []).includes(k));
  return keys.map((k) => { const list = groups[k], many = list.length > 24;
    return `<div class="lrow"><span class="lk">${LINK_WORD[k][dir === "to" ? 0 : 1]}</span><span class="lv">${list.slice(0, 24).map(nodeChip).join("")}${many ? `<span class="muted"> and ${list.length - 24} more</span>` : ""}</span></div>`; }).join("");
}
function checkView() {
  const head = `<div class="ovhead"><div><div class="h1">Check mod</div><div class="muted">Everything a build would refuse, plus what links your units, buildings and upgrades to the game: who makes them, what they need, what uses them.</div></div><span class="grow"></span>
      <button class="btn" data-act="chk-run" ${S.chkBusy ? "disabled" : ""}>${ic(S.chkBusy ? "i-spin" : "i-reset")}${S.chk ? "Check again" : "Check"}</button>
      <button class="btn ${S.chk && !chkCount("error") ? "primary" : ""}" data-act="test">${ic("i-play", "fill:currentColor;stroke:none")}Test in game</button></div>`;
  if (S.chkErr) return head + `<div class="banner warn">${ic("i-alert")}<div><b>The check did not run</b><p>${esc(S.chkErr)}</p></div></div>`;
  if (!S.chk) return head + `<section class="panel"><div class="empty"><p class="muted">${ic("i-spin")} Checking the mod... The first check per game version also reads how all game units, buildings and upgrades link: that takes a few minutes, once.</p></div></section>`;
  const errs = chkCount("error"), warns = chkCount("warning");
  const sum = !errs && !warns ? `<div class="banner ok">${ic("i-check")}<div><b>No problems found</b><p>The mod builds, every own unit can be made in game and nothing it needs is out of reach.</p></div></div>`
    : `<div class="banner ${errs ? "bad" : "warn"}">${ic("i-alert")}<div><b>${errs ? plural(errs, "problem") + " stop the build" : "The mod builds"}${warns ? (errs ? ", " : " but ") + plural(warns, "warning") : ""}</b><p>${errs ? "Fix the red ones first: the build refuses the mod until then." : "Warnings do not stop the build; in game the unit or button may never show up."}</p></div></div>`;
  const issues = S.chk.issues.length ? `<section class="panel issues">${S.chk.issues.map((i) => `<div class="issue ${i.level}">${ic(i.level === "error" ? "i-alert" : "i-info")}<div><b>${esc(i.title || i.name || i.where || "Recipe")}</b>${i.name && i.title && i.title !== i.name ? ` <span class="muted">${esc(i.name)}</span>` : ""}${i.where && i.name ? ` <span class="muted">${esc(i.where)}</span>` : ""}<p>${esc(i.msg)}${!i.name && i.where ? ` <span class="muted">(${esc(i.where)})</span>` : ""}</p></div>${i.name ? `<button class="btn sm ghost" data-links="${esc(i.name)}">Links</button>` : ""}</div>`).join("")}</section>` : "";
  const objs = S.chk.objects.length ? `<div class="side-h" style="padding:16px 0 8px">Your blueprints and their links<span class="grow"></span>${S.chk.objects.length}</div>
      <div class="lgrid">${S.chk.objects.map((o) => `<section class="panel lcard ${S.chkSel && S.chkSel.node.name === o.node.name ? "on" : ""}"><div class="lhead"><b>${esc(o.node.title || o.node.name)}</b>${OWNER_BADGE[o.node.owner] || ""}<span class="muted">${esc(KIND_WORD[o.node.kind] || o.node.kind)} &middot; ${esc(o.node.name)}</span></div>
        ${linkRows(o, "from", ["uses"]) + linkRows(o, "to") + linkRows(o, "from", Object.keys(LINK_WORD).filter((k) => k !== "uses")) || `<p class="muted" style="margin:0">No links.</p>`}</section>`).join("")}</div>`
    : `<p class="muted">This mod has no blueprints of its own yet.</p>`;
  const sel = S.chkSel ? `<section class="panel lcard picked" id="chk-sel"><div class="lhead"><b>${esc(S.chkSel.node.title || S.chkSel.node.name)}</b>${OWNER_BADGE[S.chkSel.node.owner] || ""}<span class="muted">${esc(KIND_WORD[S.chkSel.node.kind] || S.chkSel.node.kind)} &middot; ${esc(S.chkSel.node.name)}</span><span class="grow"></span><button class="btn sm ghost icon" data-act="chk-unsel" title="Close">${ic("i-x")}</button></div>
      ${linkRows(S.chkSel, "from", ["uses"]) + linkRows(S.chkSel, "to") + linkRows(S.chkSel, "from", Object.keys(LINK_WORD).filter((k) => k !== "uses")) || `<p class="muted" style="margin:0">Nothing links to it and it links to nothing.</p>`}</section>` : "";
  return head + sum + issues + sel + objs;
}
async function runCheck() {
  if (S.chkBusy) return;
  S.chkBusy = true; S.chkErr = null;
  if (S.view === "check") renderMain();
  try { S.chk = await api("check"); }
  catch (e) { S.chkErr = msgText(e); }
  finally { S.chkBusy = false; }
  renderSide();
  if (S.view === "check") renderMain();
}
async function showLinks(name) {
  try { S.chkSel = await api("links", { name }); }
  catch (e) { toast("err", "No links", msgText(e)); return; }
  if (S.view !== "check") { await goView("check"); return; }
  renderMain();
  const n = $("#chk-sel"); if (n) n.scrollIntoView({ block: "nearest" });
}

/* ---------- tech tree (spec 11.3): how a player gets one unit / building / upgrade, read-only ---------- */
const TT_KIND = { squad: ["Unit", "i-users"], building: ["Building", "i-house"], upgrade: ["Upgrade", "i-bolt"] };
const TT_FLAG = { missing: ["bad", "not in the game or this mod"], "not given": ["warn", "nothing hands it out: stays locked"],
  script: ["info", "handed out by the game mode or a script"], "not made": ["warn", "nothing makes it"] };
const TT_OPENS = [["unlocks", "Unlocks"], ["locks out", "Locks out"], ["produces", "Produces"], ["builds", "Builds"], ["researches", "Researches"]];
const ttTree = (n) => ["sbps", "upgrade"].includes(n.kind) || (n.kind === "ebps" && S.tt.names && S.tt.names.has(n.name));
const ttChip = (n) => ttTree(n) ? `<button class="chip lnk ${n.owner === "missing" ? "bad" : ""}" data-tt="${esc(n.name)}" title="${esc(n.name)} (${esc(KIND_WORD[n.kind] || n.kind || "not in the game")}). Click: its tech tree.">${esc(n.title || n.name)}${n.owner === "new" || n.owner === "changed" ? ` <small>${n.owner === "new" ? "own" : "changed"}</small>` : ""}</button>` : nodeChip(n);
const ttFlags = (fs) => (fs || []).map((f) => `<span class="ttflag ${TT_FLAG[f][0]}">${esc(TT_FLAG[f][1])}</span>`).join("");
function ttGet(get, short) {
  const ks = Object.keys(get || {});
  if (!ks.length) return short ? "" : `<span class="muted">Nothing in a menu or ability names it.</span>`;
  return ks.map((k) => { const l = get[k], n = short ? 3 : 12;
    return `<span class="ttget"><span class="muted">${esc(k)}</span> ${l.slice(0, n).map(ttChip).join("")}${l.length > n ? `<span class="muted">and ${l.length - n} more</span>` : ""}</span>`; }).join("");
}
function ttRow(r) {
  const n = r.node, how = r.neg ? "not with" : r.how === "requires_any" ? "one of" : "needs";
  const cut = r.cut === "loop" ? `<span class="ttflag bad">loop: it needs itself further up</span>` : r.cut === "deep" ? `<button class="link" data-tt="${esc(n.name)}">more...</button>` : "";
  return `<div class="tt-row"><div class="tt-line"><span class="tt-how ${r.neg ? "neg" : ""}">${how}</span>${ttChip(n)}${ttFlags(r.flags)}${cut}${r.neg ? "" : ttGet(r.get, true)}</div>${r.needs && r.needs.length ? `<div class="tt-kids">${r.needs.map(ttRow).join("")}</div>` : ""}</div>`;
}
function techView() {
  const T = S.tt, q = T.q.trim().toLowerCase(), facs = [["", "All"], ...Object.entries(FACTIONS).map(([k, f]) => [k, f.short, f.name])];
  const kinds = [["", "All"], ["squad", "Units"], ["building", "Buildings"], ["upgrade", "Upgrades"]];
  let list;
  if (T.err) list = `<p class="muted">${esc(T.err)}</p>`;
  else if (!T.list) list = `<p class="muted">${ic("i-spin")} Reading units, buildings and upgrades... The first time per game version this also reads how they all link: a few minutes, once.</p>`;
  else {
    const hit = (x) => (!T.fac || x.faction === T.fac) && (!T.kind || x.kind === T.kind) && (T.every || x.mp || x.owner !== "stock")
      && (!q || (x.title || "").toLowerCase().includes(q) || x.name.includes(q));
    const pool = T.list.filter(hit);
    list = pool.length ? `<div class="tiles one">${pool.slice(0, 300).map((x) => `<button class="tile ${T.sel === x.name ? "on" : ""}" data-tt="${esc(x.name)}" title="${esc(x.name)}"><span class="gic">${ic(TT_KIND[x.kind][1])}</span><span class="txt"><b>${esc(x.title || pretty(x.name))}</b><small>${x.faction ? dot(x.faction) + " " + esc(facOf(x.faction).short) + " &middot; " : ""}${TT_KIND[x.kind][0]}${x.owner !== "stock" ? " &middot; " + (x.owner === "new" ? "own" : "changed") : ""} &middot; ${esc(x.name)}</small></span></button>`).join("")}</div>`
      + (pool.length > 300 ? `<p class="muted" style="font-size:12px">First 300 shown: search to see the rest.</p>` : "")
      : `<p class="muted">Nothing matches.</p>`;
  }
  return `<div class="bv"><div class="lib-left">
    <div class="lib-bar"><div><div class="h1" style="font-size:22px">Tech tree</div><div class="muted">How a player gets a unit, building or upgrade: what it needs, where that is built or researched, and what it opens.</div></div>
      <div class="lib-row"><div class="search" style="width:220px">${ic("i-search")}<input class="input" id="ttq" placeholder="Search" value="${esc(T.q)}"></div>
        <div class="facs">${kinds.map(([k, t]) => `<button class="chip ${T.kind === k ? "on" : ""}" data-ttkind="${k}">${t}</button>`).join("")}</div>
        <div class="facs">${facs.map(([k, t, n]) => `<button class="chip ${T.fac === k ? "on" : ""}" data-ttfac="${k}" title="${esc(n || "All factions")}">${k ? dot(k) : ""}${t}</button>`).join("")}</div>
        <label class="muted" style="display:inline-flex;gap:6px;align-items:center;cursor:pointer;font-size:12px"><input type="checkbox" id="tt-every" ${T.every ? "checked" : ""}>Also campaign and other</label></div></div>
    <div class="lib-list">${list}</div></div>
    <div class="scroll" id="scroll"><div class="page">${ttPage()}</div></div></div>`;
}
function ttPage() {
  const T = S.tt;
  if (!T.sel) return `<div class="empty" style="margin:40px auto"><div class="big">${ic("i-target")}</div><h3>Pick a unit, building or upgrade</h3><p>See its unlock path back to the start, and what it opens. Click any name in the tree to follow it.</p></div>`;
  if (T.perr) return `<div class="banner warn">${ic("i-alert")}<div><b>Could not read ${esc(T.sel)}</b><p>${esc(T.perr)}</p></div></div>`;
  const p = T.page;
  if (!p || p.node.name !== T.sel) return `<p class="muted">${ic("i-spin")} Reading the tech tree...</p>`;
  const n = p.node, kw = n.kind === "sbps" ? "Unit" : n.kind === "upgrade" ? "Upgrade" : "Building";
  const own = n.owner !== "stock" && n.kind !== "upgrade" && !!mineRow(n.name);
  // campaign / other stock items stay out unless the list shows them too (stock _sp buildings name _mp ones)
  const keep = (x) => T.every || x.owner !== "stock" || x.name.endsWith("_mp");
  let hid = 0;
  const opens = TT_OPENS.map(([k, t]) => { const all = p.opens[k] || [], l = all.filter(keep); hid += all.length - l.length; return [t, l]; })
    .filter(([, l]) => l.length).map(([t, l]) => `<div class="lrow"><span class="lk">${t}</span><span class="lv">${l.slice(0, 40).map(ttChip).join("")}${l.length > 40 ? `<span class="muted"> and ${l.length - 40} more</span>` : ""}</span></div>`).join("")
    + (hid ? `<p class="muted" style="font-size:12px;margin:6px 0 0">${plural(hid, "campaign or other item")} hidden: tick "Also campaign and other" to see them.</p>` : "");
  return `<div class="ovhead"><div><div class="h1">${esc(n.title || pretty(n.name))}</div><div class="muted">${n.faction ? dot(n.faction) + " " + esc(facOf(n.faction).name) + " &middot; " : ""}${kw} &middot; <span class="mono">${esc(n.name)}</span> ${OWNER_BADGE[n.owner] || ""}</div></div><span class="grow"></span>
      ${own ? `<button class="btn" data-own="${esc(n.name)}">${ic("i-gear")}Open ${kw.toLowerCase()}</button>` : ""}${n.kind === "upgrade" ? `<button class="btn" data-act="tt-up">${ic("i-bolt")}Open in Upgrades</button>` : ""}
      <button class="btn ghost" data-links="${esc(n.name)}">Links</button></div>
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-hammer")}</span><div><h3>How players get it</h3><small>The menus, research lists and abilities that name it</small></div></div>
      <div style="padding:12px;display:flex;flex-direction:column;gap:6px">${ttGet(p.get)}${p.flags.length ? `<div>${ttFlags(p.flags)}</div>` : ""}</div></section>
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-lock")}</span><div><h3>Unlock path</h3><small>What it needs, and where each of those comes from (${TT_DEPTH} levels back)</small></div></div>
      <div class="tt">${p.needs.length ? p.needs.map(ttRow).join("") : `<p class="muted" style="margin:0">It needs nothing: once something makes it, players can get it.</p>`}${p.cut_rows ? `<p class="muted" style="font-size:12px">Long tree: the rest is cut. Click a name to follow it.</p>` : ""}</div></section>
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-right")}</span><div><h3>What it opens</h3><small>What needs it, and what it makes</small></div></div>
      <div style="padding:12px">${opens || `<span class="muted">Nothing needs it and it makes nothing.</span>`}</div></section>`;
}
const TT_DEPTH = 4;   // tech.py TREE_DEPTH
async function loadTech() {
  if (S.tt.list) return;
  S.tt.err = null;
  try { S.tt.list = await api("tech_items"); S.tt.names = new Set(S.tt.list.filter((x) => x.kind === "building").map((x) => x.name)); }
  catch (e) { S.tt.err = msgText(e); S.tt.list = []; }
  if (S.view === "tech") renderMain();
}
async function openTt(name) {
  S.tt.sel = name; S.tt.perr = null;
  if (S.view !== "tech") { await goView("tech"); return; }
  renderMain();
  try { S.tt.page = await api("tech_tree", { name }); }
  catch (e) { S.tt.perr = msgText(e); }
  if (S.view === "tech" && S.tt.sel === name) { renderMain(); const s = $("#scroll"); if (s) s.scrollTop = 0; }
}

/* ---------- buildings (editor expansion spec 10) ---------- */
function buildingsView() {
  const B = S.bv, facs = [["", "All"], ...Object.entries(FACTIONS).map(([k, f]) => [k, f.short, f.name])];
  const pool = (B.list || []).filter((b) => (!B.fac || b.faction === B.fac) && (B.every || b.mp || b.owner !== "stock"));
  const list = B.err ? `<p class="muted">${esc(B.err)}</p>` : !B.list ? `<p class="muted">${ic("i-spin")} Reading the buildings... The first time per game version this also reads how all game units, buildings and upgrades link: a few minutes, once.</p>`
    : pool.length ? pool.map((b) => `<button class="tile ${B.sel === b.name ? "on" : ""}" data-bv="${esc(b.name)}" title="${esc(b.name)}"><span class="gic">${ic("i-house")}</span><span class="txt"><b>${esc(b.title || bname(b.name))}</b><small>${dot(b.faction)} ${esc(facOf(b.faction).short)} &middot; ${plural(b.units, "unit")}${b.owner !== "stock" ? " &middot; " + (b.owner === "new" ? "own" : "changed") : ""}</small></span></button>`).join("")
    : `<p class="muted">No building with a production menu here.</p>`;
  return `<div class="bv"><div class="lib-left">
    <div class="lib-bar"><div><div class="h1" style="font-size:22px">Buildings</div><div class="muted">What each building makes and researches, as the game reads it with your mod.</div></div>
      <div class="lib-row"><div class="facs">${facs.map(([k, t, n]) => `<button class="chip ${B.fac === k ? "on" : ""}" data-bvfac="${k}" title="${esc(n || "All factions")}">${k ? dot(k) : ""}${t}</button>`).join("")}</div>
        <label class="muted" style="display:inline-flex;gap:6px;align-items:center;cursor:pointer;font-size:12px"><input type="checkbox" id="bv-every" ${B.every ? "checked" : ""}>Also campaign and other buildings</label></div></div>
    <div class="lib-list"><div class="tiles one">${list}</div></div></div>
    <div class="scroll" id="scroll"><div class="page">${bvPage()}</div></div></div>`;
}
function bvPage() {
  const B = S.bv;
  if (!B.sel) return `<div class="empty" style="margin:40px auto"><div class="big">${ic("i-house")}</div><h3>Pick a building</h3><p>See its production grid: which unit sits in which button, which ones share a button and what unlocks each.</p></div>`;
  if (B.perr) return `<div class="banner warn">${ic("i-alert")}<div><b>Could not read ${esc(B.sel)}</b><p>${esc(B.perr)}</p></div></div>`;
  const p = B.page;
  if (!p || p.building.name !== B.sel) return `<p class="muted">${ic("i-spin")} Reading the building...</p>`;
  const b = p.building, own = b.own;
  const uRow = (u) => {
    const mine = u.owner === "new";
    const chip = (n) => nodeChip(n.title === u.title ? { ...n, title: "" } : n);   // an unlock often has the unit's own title: show its key
    const needs = u.needs.length ? `<span class="bneed">needs ${u.needs.map(chip).join("")}</span>` : "";
    const nots = u.needs_not.length ? `<span class="bneed">not with ${u.needs_not.map(chip).join("")}</span>` : "";
    return `<div class="bunit ${mine ? "mine" : ""}"><button class="link bname" ${mine ? `data-own="${esc(u.name)}"` : `data-links="${esc(u.name)}"`} title="${esc(u.name)}">${esc(u.title || u.name)}</button>${OWNER_BADGE[u.owner] || ""}${needs}${nots}</div>`;
  };
  const grid = p.has_menu ? `<div class="bgrid">${p.cells.map((c) => `<div class="bcell ${c.units.length ? "" : "free"} ${c.units.length > 1 ? "multi" : ""}"><div class="bkey"><span class="no">${KEYS[c.cell]}</span>${c.units.length > 1 ? `<small>${c.units.length} share this button</small>` : ""}</div>${c.units.length ? c.units.map(uRow).join("") : `<span class="muted">Free</span>`}</div>`).join("")}</div>
      <small class="muted">Letters are the game's hotkeys. Units that share a button each show only once their unlock is met. Click a unit for its links${own ? "" : "; your own units open their page"}.</small>`
    : `<p class="muted">This building has no production menu.</p>`;
  const off = p.off_grid.length ? `<div class="kvs" style="margin-top:10px">${kv("Off the grid", p.off_grid.map((u) => esc(u.title || u.name) + ` <span class="muted">(value ${u.cell})</span>`).join(", "), "", "", "made outside the 12 buttons")}</div>` : "";
  return `<div class="ovhead"><div><div class="h1">${esc(b.title || bname(b.name))}</div><div class="muted">${dot(b.faction)} ${esc(facOf(b.faction).name)} &middot; <span class="mono">${esc(b.key)}</span> ${OWNER_BADGE[b.owner] || ""}</div></div><span class="grow"></span>
      ${own ? `<button class="btn" data-own="${esc(b.key)}">${ic("i-gear")}Open building</button>` : ""}
      ${p.has_menu ? `<button class="btn primary" data-act="bv-new">${ic("i-plus")}Make a new unit here</button>` : ""}
      <button class="btn ghost" data-links="${esc(b.name)}">Links</button></div>
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-house")}</span><div><h3>Production</h3><small>The 3 x 4 build menu</small></div></div><div style="padding:12px">${grid}${off}</div></section>
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-bolt")}</span><div><h3>Research</h3><small>Upgrades bought at this building</small></div></div><div style="padding:12px">${p.research.length ? p.research.map(nodeChip).join("") : `<span class="muted">None.</span>`}</div></section>
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-hammer")}</span><div><h3>Built by</h3><small>Units whose construction menu has it</small></div></div><div style="padding:12px">${p.built_by.length ? p.built_by.map(nodeChip).join("") : `<span class="muted">${b.faction ? "No unit builds it (a starting building, or placed by the game)." : "Placed on maps."}</span>`}</div></section>`;
}
async function loadBuildings() {
  S.bv.err = null;
  try { S.bv.list = await api("production_buildings"); }
  catch (e) { S.bv.err = msgText(e); S.bv.list = []; }
  if (S.view === "buildings") renderMain();
}
async function openBv(name) {
  S.bv.sel = name; S.bv.perr = null;
  renderMain();
  try { S.bv.page = await api("production", { building: name }); }
  catch (e) { S.bv.perr = msgText(e); }
  if (S.view === "buildings" && S.bv.sel === name) renderMain();
}

