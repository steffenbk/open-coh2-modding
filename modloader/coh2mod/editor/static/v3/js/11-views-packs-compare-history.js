"use strict";
/* ---------- packs (spec 13): share objects as a .coh2pack, bring a pack in, depend on one ---------- */
const PK_KIND = { unit: "Unit", building: "Building", weapon: "Weapon", upgrade: "Upgrade", commander: "Commander", commander_ability: "Commander ability", ability: "Ability", gun: "Gun look", gunmesh: "Gun model", effect: "Effect", sounds: "Sound swap", fx: "Effect swap" };
const pkKind = (k) => PK_KIND[k] || pretty(k);
const pkSize = (n) => n >= 1048576 ? r2(n / 1048576) + " MB" : Math.ceil(n / 1024) + " KB";
const PK_CLASH = { key: "name", model: "model name", override: "game blueprint it changes", swap: "swap" };
function pkClashes(id) { return S.pk.prev.clashes.filter((c) => c.object === id); }
/* What the preview's choices send. open = objects still without an answer. */
function pkChoices() {
  const P = S.pk, skip = [], replace = [], renames = {}, open = [];
  for (const o of P.prev.objects) {
    const how = P.how[o.id] || "", rows = pkClashes(o.id);
    if (how === "skip") skip.push(o.id);
    else if (how === "replace") replace.push(o.id);
    else if (how === "rename") for (const c of rows) renames[c.name] = (P.names[c.name] ?? c.suggest ?? "").trim();
    else if (rows.length) open.push(o.id);
  }
  return { skip, replace, renames, open, files: P.prev.files.clash.length ? P.files : null };
}
function pkPreview() {
  const P = S.pk, v = P.prev;
  if (P.perr) return `<div class="banner warn">${ic("i-alert")}<div><b>Could not read the pack</b><p>${esc(P.perr)}</p></div><div class="acts"><button class="btn ghost" data-act="pk-close">Close</button></div></div>`;
  if (!v) return "";
  const c = pkChoices(), merging = !!v.merge, bad = v.refuse || v.needs_packs.length;
  const row = (o) => {
    const rows = pkClashes(o.id), how = P.how[o.id] || "";
    const rename = rows.length && rows.every((x) => x.can_rename), rep = rows.length && rows.every((x) => x.can_replace);
    const opts = rows.length
      ? `${how ? "" : `<option value="" selected>Choose...</option>`}${rename ? `<option value="rename" ${how === "rename" ? "selected" : ""}>Bring in under a new name</option>` : ""}${rep ? `<option value="replace" ${how === "replace" ? "selected" : ""}>Replace mine</option>` : ""}<option value="skip" ${how === "skip" ? "selected" : ""}>Leave out</option>`
      : `<option value="" ${how ? "" : "selected"}>Bring in</option><option value="skip" ${how === "skip" ? "selected" : ""}>Leave out</option>`;
    return `<tr><td><b>${esc(o.title)}</b><br><small class="muted">${esc(pkKind(o.kind))} &middot; <span class="mono">${esc(o.key)}</span></small></td>
      <td>${rows.length ? rows.map((x) => `<div><span class="badge dirty">Clash</span> <small>${esc(PK_CLASH[x.type] || x.type)} <span class="mono">${esc(x.name)}</span> is also in ${esc(x.with)}</small>${how === "rename" ? `<div style="margin-top:4px"><input class="input mono" data-pkn="${esc(x.name)}" value="${esc(P.names[x.name] ?? x.suggest ?? "")}" aria-label="New name for ${esc(x.name)}"></div>` : ""}</div>`).join("") : `<span class="badge new">New</span>`}</td>
      <td><select class="input" data-pkh="${esc(o.id)}" aria-label="What to do with ${esc(o.title)}">${opts}</select></td></tr>`;
  };
  return `<section class="panel" style="margin-bottom:14px" id="pk-prev"><div class="panel-h"><span class="gic">${ic("i-search")}</span><div><h3>${esc(v.id)} ${esc(v.version)}</h3><small>${merging ? "Copy this dependency into your project" : "What is in this pack"}${v.mod && v.mod.name ? " &middot; from " + esc(v.mod.name) : ""}${v.mod && v.mod.author ? " by " + esc(v.mod.author) : ""}</small></div><span class="right"><button class="btn sm ghost icon" data-act="pk-close" title="Close">${ic("i-x")}</button></span></div>
    ${v.refuse ? `<div class="banner warn" style="margin:12px 14px 0">${ic("i-alert")}<div><b>This pack cannot be used here</b><p>It was ${esc(v.refuse)}.</p></div></div>` : ""}
    ${v.needs_packs.length ? `<div class="banner warn" style="margin:12px 14px 0">${ic("i-alert")}<div><b>It needs other packs</b><p>Add ${esc(v.needs_packs.join(", "))} first: its objects name them.</p></div></div>` : ""}
    <table class="t"><thead><tr><th>Object</th><th>In your project</th><th>What to do</th></tr></thead><tbody>${v.objects.map(row).join("")}</tbody></table>
    <div style="padding:10px 14px"><small class="muted">Files: ${plural(v.files.new.length, "new file")}, ${v.files.same.length} same as yours, ${v.files.clash.length} different.</small>
    ${v.files.clash.length ? `<div class="field" style="margin-top:8px"><span>${plural(v.files.clash.length, "file differs", "files differ")} from yours (${esc(v.files.clash[0])}${v.files.clash.length > 1 ? "..." : ""})</span><select class="input" id="pk-files"><option value="subfolder" ${P.files === "subfolder" ? "selected" : ""}>Put the pack's files in a subfolder (yours stay, recommended)</option><option value="replace" ${P.files === "replace" ? "selected" : ""}>Replace my files with the pack's</option><option value="keep" ${P.files === "keep" ? "selected" : ""}>Keep my files, the pack's objects use them</option></select></div>` : ""}</div>
    <div class="rq-foot">${c.open.length ? `<span class="why">Choices open: ${c.open.length}</span>` : ""}<span class="grow"></span>
      ${merging ? "" : `<button class="btn" data-act="pk-add-dep" ${bad || P.busy || v.clashes.length ? "disabled" : ""} title="${v.clashes.length ? "A dependency has to fit as it is: it clashes with what your project has. Copy it into your project instead, or solve the clashes first." : "Stays read-only, and every build reads it."}">${ic("i-lock")}Use as dependency</button>`}
      <button class="btn primary" data-act="pk-import" ${bad || P.busy || c.open.length ? "disabled" : ""}>${ic("i-copy")}${P.busy ? "Working..." : "Copy into my project"}</button></div></section>`;
}
function pkExport(d) {
  const P = S.pk, picked = d.objects.filter((o) => P.picked[o.id]);
  const also = new Set();
  for (const o of picked) for (const b of o.brings) if (!P.picked[b]) also.add(b);
  const title = (id) => { const o = d.objects.find((x) => x.id === id); return o ? o.title : id; };
  const none = !d.objects.length;
  const can = !none && !P.busy && (P.whole || picked.length);
  return `<section class="panel" style="margin-bottom:14px"><div class="panel-h"><span class="gic">${ic("i-up")}</span><div><h3>Share from this project</h3><small>Makes a pack file with the recipes and their art and sounds, for another modder or another of your projects.</small></div></div>
    <div style="padding:12px 14px;display:flex;flex-direction:column;gap:10px">
    ${none ? `<p class="muted" style="margin:0">This project has nothing of its own to share yet.</p>` : `
    <div class="facs"><button class="chip ${P.whole ? "on" : ""}" data-pkwhole="1">Whole project (${d.objects.length})</button><button class="chip ${P.whole ? "" : "on"}" data-pkwhole="0">Pick objects</button></div>
    ${P.whole ? "" : `<div class="tiles">${d.objects.map((o) => `<label class="tile ${P.picked[o.id] ? "on" : ""}" title="${esc(o.id)}"><input type="checkbox" data-pkp="${esc(o.id)}" ${P.picked[o.id] ? "checked" : ""}><span class="txt"><b>${esc(o.title)}</b><small>${esc(pkKind(o.kind))}</small></span></label>`).join("")}</div>
    ${also.size ? `<small class="muted">Also brings what they need: ${[...also].map((x) => esc(title(x))).join(", ")}.</small>` : ""}`}
    <div class="grid2"><div class="field"><span>Pack id</span><input class="input mono" id="pk-id" value="${esc(P.id || d.id)}"></div><div class="field"><span>Version</span><input class="input mono" id="pk-version" value="${esc(P.version || d.version)}"></div></div>`}
    ${P.done ? `<div class="banner" style="margin:0">${ic("i-check", "color:var(--ok)")}<div><b>Made ${esc(P.done.file)}</b><p>${plural(P.done.objects.length, "object")}, ${pkSize(P.done.size)}.${P.done.depends.length ? " It needs " + esc(P.done.depends.map((x) => x.id + " " + x.version).join(", ")) + " too: give that pack along." : ""}</p></div><div class="acts"><button class="btn" data-act="pk-show">${ic("i-folder")}Show the file</button></div></div>` : ""}</div>
    ${none ? "" : `<div class="rq-foot"><span class="grow"></span><button class="btn primary" data-act="pk-export" ${can ? "" : "disabled"}>${ic("i-up")}${P.busy ? "Working..." : "Make the pack"}</button></div>`}</section>`;
}
function packsView() {
  const P = S.pk, d = P.data;
  const head = `<div class="ovhead"><div><div class="h1">Packs</div><div class="muted">Share parts of a mod as a pack file, and bring packs from others into this one.</div></div></div>`;
  if (P.err) return head + `<div class="banner warn">${ic("i-alert")}<div><b>Could not read the packs</b><p>${esc(P.err)}</p></div></div>`;
  if (!d) return head + `<p class="muted">${ic("i-spin")} Reading...</p>`;
  const fileRow = (f) => `<tr><td><b>${esc(f.id || f.file)}</b>${f.version ? " " + esc(f.version) : ""}<br><small class="muted mono">${esc(f.file)}</small></td><td><small>${esc(f.where)}</small></td>
    <td>${f.error ? `<span class="badge dirty" title="${esc(f.error)}">Not readable</span>` : f.refuse ? `<span class="badge dirty" title="${esc(f.refuse)}">Other game build</span>` : f.dependency ? `<span class="badge stock">In use</span>` : plural(f.objects, "object")}</td><td><small>${pkSize(f.size)}</small></td>
    <td style="text-align:right">${f.error ? "" : `<button class="btn sm" data-pklook="${esc(f.path)}">Look inside</button>`}</td></tr>`;
  return head + pkPreview() + `<section class="panel" style="margin-bottom:14px"><div class="panel-h"><span class="gic">${ic("i-down")}</span><div><h3>Bring a pack in</h3><small>Nothing changes until you made a choice for every clash.</small></div></div>
    ${d.files.length ? `<table class="t"><tbody>${d.files.map(fileRow).join("")}</tbody></table>` : `<p class="muted" style="padding:12px 14px;margin:0">No pack files found in this project's packs and exports folders, the exports of projects beside it, or Downloads.</p>`}
    <div style="padding:10px 14px"><div class="field"><span>Or paste the full path of a pack file</span><div class="inline"><input class="input mono" id="pk-path" value="${esc(P.path)}" placeholder="like C:\\Users\\me\\Desktop\\tanks-1.0.coh2pack"><button class="btn" data-act="pk-look">Look inside</button></div></div></div></section>
    <section class="panel" style="margin-bottom:14px"><div class="panel-h"><span class="gic">${ic("i-lock")}</span><div><h3>Packs this mod depends on</h3><small>Every build reads them; their objects stay read-only here and go into your mod.</small></div></div>
    ${d.deps.length ? `<table class="t"><tbody>${d.deps.map((x) => `<tr><td><b>${esc(x.id)}</b> ${esc(x.version)}<br><small class="muted">${esc(x.objects.slice(0, 6).map((o) => o.title || o.key).join(", "))}${x.objects.length > 6 ? " and " + (x.objects.length - 6) + " more" : ""}</small></td><td style="text-align:right;white-space:nowrap"><button class="btn sm" data-pkmerge="${esc(x.id)}">${ic("i-copy", "width:13px")}Copy into my project</button> <button class="btn sm ghost danger" data-pkdrop="${esc(x.id)}">Remove</button></td></tr>`).join("")}</tbody></table>` : `<p class="muted" style="padding:12px 14px;margin:0">None. Look inside a pack above and choose "Use as dependency".</p>`}</section>` + pkExport(d);
}
async function loadPacks() {
  S.pk.err = null;
  try { S.pk.data = await api("packs"); }
  catch (e) { S.pk.err = msgText(e); S.pk.data = null; }
  if (S.view === "packs") renderMain();
}
async function pkLook(params) {
  const P = S.pk;
  P.perr = null; P.prev = null; P.how = {}; P.names = {}; P.files = "subfolder";
  try {
    P.prev = await api("pack_preview", params);
    P.prev.merge = params.dep || "";
    for (const o of P.prev.objects) { const r = pkClashes(o.id); if (r.length && r.every((x) => x.can_rename)) P.how[o.id] = "rename"; }
  } catch (e) { P.perr = msgText(e); }
  renderMain();
  const s = $("#scroll"); if (s) s.scrollTop = 0;
}
/* A pack changes what the mod holds: every list reads again. */
async function pkChanged() {
  S.chk = null; S.ov = null; S.pk.prev = null; S.pk.done = null;
  S.up.list = null; S.ab.list = null; S.cm.list = null;
  await refreshLists();
  await loadPacks();
  renderAll();
}
async function pkImport() {
  const P = S.pk, v = P.prev, { skip, replace, renames, files } = pkChoices();
  if (replace.length && !(await ask("Replace yours?", "The objects of yours that clash are taken out of your files and the pack's go in.", "Replace", true))) return;
  P.busy = true; renderMain();
  try {
    const r = await api(v.merge ? "pack_merge_dep" : "pack_import", null, { ...(v.merge ? { id: v.merge } : { path: v.path }), skip, replace, renames, files });
    await pkChanged();
    toast("ok", "Copied into your project", plural(r.objects.length, "object") + (r.dangling.length ? ". Left out but still named by others: " + r.dangling.join(", ") + "; Check mod says what breaks." : "."));
  } catch (e) { toast("err", "Nothing changed", msgText(e)); }
  finally { P.busy = false; renderMain(); }
}
async function pkAddDep() {
  const P = S.pk;
  P.busy = true; renderMain();
  try {
    const r = await api("pack_add_dep", null, { path: P.prev.path });
    await pkChanged();
    toast("ok", "Dependency added", `${r.id} ${r.version}: ${plural(r.objects, "object")}, read-only here.`);
  } catch (e) { toast("err", "Not added", msgText(e)); }
  finally { P.busy = false; renderMain(); }
}
async function pkDrop(id) {
  if (!(await ask("Remove this dependency?", `Pack ${esc(id)} no longer goes into your mod. Its file stays in the packs folder. If your own objects name its objects, the build says so.`, "Remove"))) return;
  try { await api("pack_remove_dep", null, { id }); await pkChanged(); toast("ok", "Removed", id); }
  catch (e) { toast("err", "Not removed", msgText(e)); }
}
async function pkMakePack(overwrite) {
  const P = S.pk, d = P.data;
  P.busy = true; P.done = null; renderMain();
  try {
    const r = await api("pack_export", null, { picked: P.whole ? null : d.objects.filter((o) => P.picked[o.id]).map((o) => o.id), id: P.id || d.id, version: P.version || d.version, overwrite });
    P.busy = false;
    if (r.exists) {
      if (await ask("Replace the pack file?", `${esc(bare(r.path))} is already there. Raise the version to keep it, or replace it.`, "Replace")) return pkMakePack(true);
    } else { P.done = r; await loadPacks(); }
  } catch (e) { toast("err", "No pack made", msgText(e)); }
  finally { P.busy = false; renderMain(); }
}

/* ---------- compare (spec 14): units side by side, read-only, values as the game stores them; what this mod changes ---------- */
const CP_MAX = 4;
const cpVal = (v) => v === null || v === undefined ? "&ndash;" : v === true ? "Yes" : v === false ? "No" : v === "" ? "none" : esc(typeof v === "number" ? fmtN(v) : v);
function cpCell(pair, unit) {
  if (!pair) return `<td class="muted">&ndash;</td>`;
  const own = JSON.stringify(pair[0]) !== JSON.stringify(pair[1]);
  return `<td class="${own ? "cp-own" : ""}">${cpVal(pair[0])}${unit && pair[0] !== null ? ` <small class="muted">${esc(unit)}</small>` : ""}${own ? `<small class="muted cp-game">game: ${cpVal(pair[1])}</small>` : ""}</td>`;
}
/* One table row. pairs = the [saved, game] of each column; a row whose saved values differ is marked. */
function cpRow(label, unit, pairs, cols) {
  const vals = pairs.filter((_, i) => !cols[i].error).map((p) => JSON.stringify(p ? p[0] : null));
  const differs = new Set(vals).size > 1;
  if (S.cp.only && cols.length > 1 && !differs) return "";
  return `<tr class="${differs ? "cp-diff" : ""}"><td>${esc(label)}</td>${pairs.map((p) => cpCell(p, unit)).join("")}</tr>`;
}
const cpSec = (title, n, note) => `<tr class="cp-sec"><td colspan="${n + 1}">${esc(title)}${note ? ` <small>${esc(note)}</small>` : ""}</td></tr>`;
function cpBadge(c) {
  if (c.error) return `<span class="badge dirty">Not found</span>`;
  if (c.pack) return `<span class="badge stock">From pack ${esc(c.pack)}</span>`;
  if (c.mode === "new") return `<span class="badge new" title="${esc("Copy of " + c.copy_of)}">Yours</span>`;
  if (c.mode === "stock") return `<span class="badge changed">Changed game unit</span>`;
  return `<span class="badge stock">Game unit</span>`;
}
function cpEffect(e) {
  const v = e.value ? fmtN(e.value[0]) : "";
  const how = e.usage === "multiplication" ? "x " + v : e.usage === "addition" ? "+ " + v : (e.usage ? e.usage + " " : "") + v;
  return `<div>${esc(pretty(e.what))} <b>${esc(how)}</b>${e.target ? ` <small class="muted">${esc(e.target)}</small>` : ""}</div>`;
}
function cpVetCell(c, i) {
  const r = c.veterancy && c.veterancy.ranks[i];
  if (!r) return `<td class="muted">&ndash;</td>`;
  return `<td><div>${r.xp ? `<b>${esc(fmtN(r.xp[0]))}</b> xp` : ""}</div>${r.effects.map(cpEffect).join("")}${r.actions.map((a) => `<div>${esc(pretty(a))}</div>`).join("")}</td>`;
}
function cpCritCell(c, i) {
  const b = (c.criticals || [])[i];
  if (!b) return `<td class="muted">&ndash;</td>`;
  return `<td>${b.health !== null && b.health !== undefined ? `<div>from <b>${esc(fmtN(b.health))}</b></div>` : ""}${b.rows.map((r) => `<div>${esc(pretty(r.critical))} <small class="muted">weight ${esc(fmtN(r.weight))}</small></div>`).join("")}</td>`;
}
function cpCells(label, cells, cols) {
  const differs = new Set(cells.filter((_, i) => !cols[i].error)).size > 1;
  if (S.cp.only && cols.length > 1 && !differs) return "";
  return `<tr class="${differs ? "cp-diff" : ""}"><td>${label}</td>${cells.join("")}</tr>`;
}
function cpTable(d) {
  const cols = d.columns, n = cols.length;
  if (!n) return "";
  const stat = (c, id) => c.stats ? c.stats[id] : null;
  const heads = cols.map((c) => `<th><button class="link" ${c.error ? "disabled" : `data-own="${esc(c.key)}"`}>${esc(c.name)}</button> <button class="btn sm ghost icon" data-cpdel="${esc(c.key)}" title="Take out of the comparison">${ic("i-x", "width:12px")}</button><div class="cp-head">${c.faction ? dot(c.faction) + " " : ""}${cpBadge(c)}</div>${c.error ? `<small class="cp-err">${esc(c.error)}</small>` : `<small class="mono muted">${esc(c.key)}</small>`}</th>`).join("");
  let body = "";
  for (const s of d.sections) {
    const rows = s.rows.map((r) => cpRow(r.label, r.unit, cols.map((c) => stat(c, r.id)), cols)).join("");
    if (rows) body += cpSec(s.section, n) + rows;
  }
  const most = (get) => Math.max(0, ...cols.map(get));
  const nw = most((c) => (c.weapons || []).length);
  for (let i = 0; i < nw; i++) {
    const w = cols.map((c) => (c.weapons || [])[i]);
    const rows = d.weapon_rows.map((r) => cpRow(r.label, r.unit, w.map((x) => x && x.stats ? x.stats[r.id] : null), cols)).join("");
    if (rows || !S.cp.only || cols.length < 2) body += cpSec("Weapon " + (i + 1), n) + `<tr><td>Weapon</td>${w.map((x) => !x ? `<td class="muted">&ndash;</td>` : `<td title="${esc((x.shown && x.shown.from || []).join(", "))}"><b>${esc((x.shown && x.shown.title) || pretty(x.weapon))}</b>${x.copy ? ` <span class="badge new">Own copy</span>` : ""}<small class="mono muted cp-game">${esc(x.weapon)}</small>${x.error ? `<small class="cp-err">${esc(x.error)}</small>` : ""}</td>`).join("")}</tr>` + rows;
  }
  const count = (nn, f) => Array.from({ length: nn }, (_, i) => f(i)).join("");
  const vet = count(most((c) => c.veterancy ? c.veterancy.ranks.length : 0), (i) => cpCells(`Rank ${i + 1}`, cols.map((c) => cpVetCell(c, i)), cols));
  if (vet) body += cpSec("Veterancy", n) + vet;
  const crit = count(most((c) => (c.criticals || []).length), (i) => cpCells(`Band ${i + 1}`, cols.map((c) => cpCritCell(c, i)), cols));
  if (crit) body += cpSec("Critical hits", n, "the \"from\" value looks like the health left, 1 = full: our reading of the game data, not proven") + crit;
  return `<section class="panel cp-wrap"><table class="t cp"><thead><tr><th></th>${heads}</tr></thead><tbody>${body}</tbody></table></section>`;
}
function cpPicker() {
  const P = S.cp, q = P.q.trim().toLowerCase(), have = new Set(P.keys.map((k) => k.toLowerCase()));
  const hit = (u) => !q || (u.name || "").toLowerCase().includes(q) || u.squad.toLowerCase().includes(q);
  const mine = new Set(S.mine.map((u) => u.squad.toLowerCase()));
  const pool = [...S.mine, ...(q ? S.stockAll.filter((u) => !mine.has(u.squad.toLowerCase())) : [])].filter((u) => hit(u) && !have.has(u.squad.toLowerCase())).slice(0, 16);
  const full = P.keys.length >= CP_MAX;
  return `<section class="panel" style="margin-bottom:14px"><div style="padding:12px 14px;display:flex;flex-direction:column;gap:10px">
    <div class="field"><span>Add a unit (your own, or type to find a game unit; up to ${CP_MAX})</span><input class="input" id="cpq" value="${esc(P.q)}" placeholder="Search by name or key" ${full ? "disabled" : ""}></div>
    ${full ? `<small class="muted">Four units is the most: take one out to add another.</small>` : pool.length ? `<div class="facs">${pool.map((u) => `<button class="chip" data-cpadd="${esc(u.squad)}" title="${esc(u.squad)}">${dot(u.faction)} ${esc(u.name || u.squad)}</button>`).join("")}</div>` : `<small class="muted">${q ? "No unit matches." : "Your mod has no units yet: type to find a game unit."}</small>`}
    ${P.keys.length > 1 ? `<label class="muted" style="display:inline-flex;gap:6px;align-items:center;cursor:pointer;font-size:12px"><input type="checkbox" id="cp-only" ${P.only ? "checked" : ""}>Only rows that differ</label>` : ""}</div></section>`;
}
function cpBalance() {
  const P = S.cp, b = P.bal;
  if (P.berr) return `<div class="banner warn">${ic("i-alert")}<div><b>Could not read the changes</b><p>${esc(P.berr)}</p></div></div>`;
  if (!b) return `<p class="muted">${ic("i-spin")} Reading...</p>`;
  const pct = (r) => r.pct === null || r.pct === undefined ? "" : (r.pct > 0 ? "+" : "") + r.pct + "%";
  return `${b.problems.map((p) => `<div class="banner warn" style="margin-bottom:10px">${ic("i-alert")}<div><b>${esc(p.unit)}</b><p>${esc(p.msg)}</p></div></div>`).join("")}
    ${b.rows.length ? `<section class="panel cp-wrap"><table class="t cp"><thead><tr><th>Unit</th><th>Part</th><th>Value</th><th>Game</th><th>Yours</th><th>Change</th></tr></thead><tbody>${b.rows.map((r) => `<tr><td><button class="link" data-own="${esc(r.unit)}">${esc(r.name)}</button>${r.pack ? ` <span class="badge stock">Pack ${esc(r.pack)}</span>` : ""}</td><td><small>${esc(r.where)}</small></td><td title="${esc(r.path)}">${esc(r.label)}</td><td>${cpVal(r.stock)}</td><td class="cp-own">${cpVal(r.own)}</td><td>${esc(pct(r))}</td></tr>`).join("")}</tbody></table></section>` : `<p class="muted">Nothing yet: this mod changes no value on its units and their weapon copies.</p>`}`;
}
function compareView() {
  const P = S.cp;
  const head = `<div class="ovhead"><div><div class="h1">Compare</div><div class="muted">Units side by side, as the game stores the values. To change a value, open the unit.</div></div></div>
    <div class="facs" style="margin-bottom:14px"><button class="chip ${P.tab === "units" ? "on" : ""}" data-cptab="units">Side by side</button><button class="chip ${P.tab === "mod" ? "on" : ""}" data-cptab="mod">What this mod changes</button></div>`;
  if (P.tab === "mod") return head + cpBalance();
  return head + cpPicker() + (P.err ? `<div class="banner warn">${ic("i-alert")}<div><b>Could not compare</b><p>${esc(P.err)}</p></div></div>` : "") + (P.data ? cpTable(P.data) : P.keys.length ? `<p class="muted">${ic("i-spin")} Reading...</p>` : "");
}
async function loadCompare() {
  const P = S.cp, keys = [...P.keys];
  P.err = null;
  if (!keys.length) P.data = null;
  else {
    try { const d = await api("compare", { keys: keys.join("|") }); if (P.keys.join("|") !== keys.join("|")) return; P.data = d; }
    catch (e) { P.err = msgText(e); P.data = null; }
  }
  if (S.view === "compare") renderMain();
}
async function loadBalance() {
  S.cp.berr = null;
  try { S.cp.bal = await api("balance"); }
  catch (e) { S.cp.berr = msgText(e); S.cp.bal = null; }
  if (S.view === "compare") renderMain();
}
function cpChanged() { S.cp.q = ""; renderMain(); loadCompare(); }

/* ---------- history (spec 14): undo, redo, steps, named snapshots. Recipes + mod.toml only ---------- */
let histTimer;
function histSoon() {
  clearTimeout(histTimer);
  histTimer = setTimeout(() => api("history_state").then((h) => { S.hist = h; renderHistBtns(); }, () => {}), 150);
}
const canUndo = () => !!S.hist && (!!S.hist.undo || S.hist.outside);
const canRedo = () => !!S.hist && !!S.hist.redo && !S.hist.outside;     // a change outside the editor ends the redo steps
function renderHistBtns() {
  const u = $("#b-undo"), r = $("#b-redo");
  u.disabled = !canUndo(); r.disabled = !canRedo();
  u.title = canUndo() ? "Undo: " + (S.hist.outside ? "Changes outside the editor" : S.hist.undo) + " (Ctrl+Z)" : "Nothing to undo";
  r.title = canRedo() ? "Redo: " + S.hist.redo + " (Ctrl+Y)" : "Nothing to redo";
}
/* Undo and restore replace the files: nothing unsaved may stay on the page. */
async function histDrop() {
  if (!(await dropEdits())) return false;
  if ((upEdited() || abEdited() || cmEdited() || S.rq.dirty) && !(await ask("Drop the unsaved changes?", "Your unsaved changes on this page are lost. Saved values stay.", "Drop them"))) return false;
  S.up.ed = {}; S.ab.ed = {}; S.cm.ed = {}; S.rq = { key: null };
  return true;
}
/* The files changed under the page: every list and the open page read again. An open object that is gone closes. */
async function histReload() {
  S.chk = null; S.ov = null; S.pk.prev = null; S.pk.done = null; S.cp.bal = null; S.hs.open = ""; S.hs.files = null;
  S.up.list = null; S.ab.list = null; S.cm.list = null; S.bv.list = null; S.tt.list = null; S.slotCache = {}; S.bldCache = {};
  await refreshLists();
  if (S.view === "unit") {
    if (S.draft) { renderAll(); return; }
    try {
      await reloadUnit();
      S.u.row = mineRow(S.u.key) || stockRow(S.u.key) || S.u.row;
      S.wi = 0;
      renderAll();
    } catch (e) { S.u = null; await goView("home"); }
    return;
  }
  if (S.view !== "upgrades") S.up.sel = "";
  if (S.view !== "abilities") S.ab.sel = "";
  if (S.view !== "commanders") S.cm.sel = "";
  if (S.view === "upgrades" && S.up.sel) { S.up.page = null; await openUp(S.up.sel, true); if (S.up.perr) { S.up.sel = ""; S.up.perr = null; } }
  if (S.view === "abilities" && S.ab.sel) { S.ab.page = null; await openAb(S.ab.sel, true); if (S.ab.perr) { S.ab.sel = ""; S.ab.perr = null; } }
  if (S.view === "commanders" && S.cm.sel) { S.cm.page = null; await openCm(S.cm.kind, S.cm.sel, true); if (S.cm.perr) { S.cm.sel = ""; S.cm.perr = null; } }
  await goView(S.view);
}
async function histGo(route) {
  if (S.hs.busy || document.querySelector("dialog[open]") || !(route === "history_undo" ? canUndo() : canRedo())) return;
  if (!(await histDrop())) return;
  S.hs.busy = true;
  try {
    const r = await api(route, null, {});
    await histReload();
    toast("ok", route === "history_undo" ? "Undone" : "Redone", r.undone || r.redone);
  } catch (e) { toast("err", "Nothing changed", msgText(e)); }
  finally { S.hs.busy = false; }
}
async function hsBack(route, body, what) {
  if (S.hs.busy || !(await ask("Go back?", `The recipes return to ${esc(what)}. This is one new step: Undo returns to where you are now. Models, textures and sounds stay as they are.`, "Go back")) || !(await histDrop())) return;
  S.hs.busy = true;
  try {
    await api(route, null, body);
    await histReload();
    toast("ok", "Back", what);
  } catch (e) { toast("err", "Nothing changed", msgText(e)); }
  finally { S.hs.busy = false; }
}
async function hsDiff(id) {
  const H = S.hs;
  if (H.open === id) { H.open = ""; H.files = null; renderMain(); return; }
  H.open = id; H.files = null; renderMain();
  const [kind, ...rest] = id.split(":");
  try { const d = await api("history_diff", kind === "step" ? { step: rest[0] } : { snapshot: rest.join(":") }); if (H.open === id) H.files = d.files; }
  catch (e) { toast("err", "No comparison", msgText(e)); H.open = ""; }
  if (S.view === "history") renderMain();
}
function hsFiles() {
  const f = S.hs.files;
  if (!f) return `<p class="muted" style="margin:0">${ic("i-spin")} Reading...</p>`;
  if (!f.length) return `<p class="muted" style="margin:0">No difference.</p>`;
  const cls = (l) => l.startsWith("+") ? "add" : l.startsWith("-") ? "del" : l.startsWith("@@") ? "at" : "";
  return f.map((x) => `<div class="df"><div><b class="mono">${esc(x.file)}</b> <span class="badge ${x.state === "added" ? "new" : x.state === "removed" ? "dirty" : "changed"}">${esc(x.state)}</span></div><pre>${x.lines.map((l) => `<span class="${cls(l)}">${esc(l)}</span>`).join("\n")}</pre></div>`).join("");
}
function historyView() {
  const H = S.hs, d = H.data;
  const head = `<div class="ovhead"><div><div class="h1">History</div><div class="muted">Every save of this project, and snapshots you name yourself.</div></div></div>
    <div class="banner" style="margin-bottom:14px">${ic("i-info")}<div><b>What this keeps</b><p>The text of your recipes and mod.toml: stats, names, picks. Models, textures and sounds are not kept, so going back does not bring them back. Going back is refused if the recipes then name a file that is gone.</p></div></div>`;
  if (H.err) return head + `<div class="banner warn">${ic("i-alert")}<div><b>Could not read the history</b><p>${esc(H.err)}</p></div></div>`;
  if (!d) return head + `<p class="muted">${ic("i-spin")} Reading...</p>`;
  const diffRow = (id, n) => H.open === id ? `<tr><td colspan="${n}">${hsFiles()}</td></tr>` : "";
  const snap = (s) => `<tr><td><b>${esc(s.name)}</b>${s.same ? ` <span class="badge stock">Same as now</span>` : ""}<br><small class="muted">${esc(when(s.time))}</small></td>
    <td style="text-align:right;white-space:nowrap"><button class="btn sm" data-hsdiff="snap:${esc(s.name)}" ${s.same ? "disabled" : ""}>What would change</button> <button class="btn sm" data-hssnap="${esc(s.name)}" ${s.same ? "disabled" : ""}>Go back</button> <button class="btn sm ghost danger" data-hsdel="${esc(s.name)}">Delete</button></td></tr>${diffRow("snap:" + s.name, 2)}`;
  const step = (s) => `<tr class="${s.here ? "own" : ""}"><td><b>${esc(s.label)}</b>${s.here ? ` <span class="badge new">You are here</span>` : ""}<br><small class="muted">${esc(when(s.time))}${s.files.length ? " &middot; " + esc(s.files.join(", ")) : ""}</small></td>
    <td style="text-align:right;white-space:nowrap">${s.files.length ? `<button class="btn sm" data-hsdiff="step:${s.id}">What changed</button> ` : ""}${s.here ? "" : `<button class="btn sm" data-hsback="${s.id}" data-label="${esc(s.label)}">Go back</button>`}</td></tr>${diffRow("step:" + s.id, 2)}`;
  return head + (d.outside ? `<div class="banner warn" style="margin-bottom:14px">${ic("i-alert")}<div><b>Files changed outside the editor</b><p>A hand edit or a Blender export changed the recipes since the last step. The next save or Undo keeps them as a step of their own.</p></div></div>` : "") +
    `<section class="panel" style="margin-bottom:14px"><div class="panel-h"><span class="gic">${ic("i-flag")}</span><div><h3>Snapshots</h3><small>Named moments. They are never dropped.</small></div></div>
    ${d.snapshots.length ? `<table class="t"><tbody>${d.snapshots.map(snap).join("")}</tbody></table>` : ""}
    <div style="padding:10px 14px"><div class="inline"><input class="input" id="hs-name" value="${esc(H.name)}" maxlength="60" placeholder="Name this moment, like before the big balance pass" aria-label="Snapshot name"><button class="btn" data-act="hs-snap" ${H.name.trim() ? "" : "disabled"}>${ic("i-plus")}Save snapshot</button></div></div></section>
    <section class="panel"><div class="panel-h"><span class="gic">${ic("i-clock")}</span><div><h3>Steps</h3><small>Newest first. The last ${d.keep} are kept.</small></div></div>
    ${d.steps.length ? `<table class="t"><tbody>${d.steps.map(step).join("")}</tbody></table>` : `<p class="muted" style="padding:12px 14px;margin:0">Nothing yet: the first save starts the history.</p>`}</section>`;
}
async function loadHistory() {
  S.hs.err = null;
  try { S.hs.data = await api("history"); S.hist = { undo: S.hs.data.undo, redo: S.hs.data.redo, outside: S.hs.data.outside }; renderHistBtns(); }
  catch (e) { S.hs.err = msgText(e); S.hs.data = null; }
  if (S.view === "history") renderMain();
}
async function hsSnapshot() {
  const H = S.hs;
  try { const r = await api("history_snapshot", null, { name: H.name.trim() }); H.name = ""; await loadHistory(); toast("ok", "Snapshot saved", r.name); }
  catch (e) { toast("err", "No snapshot", msgText(e)); }
}
async function hsDelete(name) {
  if (!(await ask("Delete this snapshot?", `Snapshot ${esc(name)} goes away. The recipes do not change.`, "Delete"))) return;
  try { await api("history_snapshot_delete", null, { name }); if (S.hs.open === "snap:" + name) { S.hs.open = ""; S.hs.files = null; } await loadHistory(); }
  catch (e) { toast("err", "Not deleted", msgText(e)); }
}

const stateRank = (r) => r.pack ? 3 : r.mode === "stock" ? 2 :r.kind !== "building" && r.mode === "new" && isProgress(r.key) ? 0 : 1;
function stateBadge(r) {
  if (r.pack) return `<span class="badge stock" title="Read-only here. The Packs page can copy it into your project.">${ic("i-lock", "width:11px;height:11px")}From pack ${esc(r.pack)}</span>`;
  if (r.mode === "stock") return `<span class="badge changed">Game unit</span>`;
  if (r.kind !== "building" && isProgress(r.key)) return `<span class="badge dirty">In progress</span>`;
  return `<span class="badge new">${ic("i-check", "width:11px;height:11px")}Finished</span>`;
}

