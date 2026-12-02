"use strict";
/* ===================== EVENTS ===================== */
document.addEventListener("click", (e) => {
  const t = (s) => e.target.closest(s);
  let b;
  if ((b = t("[data-pipe]"))) {
    e.stopPropagation();
    const p = b.dataset.pipe;
    if (p === "test") runBuild(true);
    else if (p === "engine") $("#output").hidden = !$("#output").hidden;
    else if (p === "editor") goView("home");
    else if (p === "blender") openBlender();
    else api("open_launcher", null, {}).then(() => toast("info", "Launcher", "The launcher opens in a new tab."), fail("No launcher"));
    return;
  }
  if ((b = t("[data-nav]"))) { goView(b.dataset.nav); return; }
  if ((b = t("[data-ckres]"))) { igSave(b.dataset.ck, { result: b.dataset.ckres }); return; }
  if ((b = t("[data-bv]"))) { openBv(b.dataset.bv); return; }
  if ((b = t("[data-bvfac]"))) { S.bv.fac = b.dataset.bvfac; renderMain(); return; }
  if ((b = t("[data-rq]")) && !b.disabled) { rqAct(b.dataset.rq, b.dataset.path, b.dataset.fix); return; }
  if ((b = t("[data-up]"))) { openUp(b.dataset.up); return; }
  if ((b = t("[data-upfac]"))) { S.up.fac = b.dataset.upfac; renderMain(); return; }
  if ((b = t("[data-ab]"))) { openAb(b.dataset.ab); return; }
  if ((b = t("[data-abfac]"))) { S.ab.fac = b.dataset.abfac; renderMain(); return; }
  if ((b = t("[data-uab-go]"))) { const n = b.dataset.uabGo; goView("abilities").then(() => { if (S.view === "abilities") openAb(n); }); return; }
  if ((b = t("[data-uab-pick]"))) { S.u.ab.pick = b.dataset.uabPick === "1"; renderMain(); if (S.u.ab.pick) { const n = $("#uabq"); if (n) n.focus(); } return; }
  if ((b = t("[data-uab-give]")) && !b.disabled) { const n = b.dataset.uabGive; uabPost("give_ability", { ability: n, on: S.u.ab.on }, "Ability added"); return; }
  if ((b = t("[data-uab-back]"))) { uabPost("give_ability", { ability: b.dataset.uabBack, on: "squad" }, "Ability put back"); return; }
  if ((b = t("[data-uab-drop]"))) { uabPost("drop_ability", { ability: b.dataset.uabDrop }, "Ability removed"); return; }
  if ((b = t("[data-uab-own]"))) { const n = b.dataset.uabOwn; uabPost("own_unit_ability", { ability: n, key: uabOwnKey(n), name: "" }, "Own copy made: click its key to set cost and timers"); return; }
  if ((b = t("[data-abcell]")) && !b.disabled) { const v = b.dataset.abcell === "game" ? null : +b.dataset.abcell; if (v === S.ab.page.cell) delete S.ab.ed.cell; else S.ab.ed.cell = v; renderMain(); return; }
  if ((b = t("[data-abgive-del]"))) { const g = [...("give_to" in S.ab.ed ? S.ab.ed.give_to : S.ab.page.give_to)]; g.splice(+b.dataset.abgiveDel, 1); S.ab.ed.give_to = g; renderMain(); return; }
  if ((b = t("[data-cptab]"))) { S.cp.tab = b.dataset.cptab; renderMain(); if (S.cp.tab === "mod") loadBalance(); return; }
  if ((b = t("[data-cpadd]"))) { if (S.cp.keys.length < CP_MAX) S.cp.keys.push(b.dataset.cpadd); cpChanged(); return; }
  if ((b = t("[data-cpdel]"))) { S.cp.keys = S.cp.keys.filter((k) => k !== b.dataset.cpdel); cpChanged(); return; }
  if ((b = t("[data-cpwith]"))) { const k = b.dataset.cpwith; if (!S.cp.keys.some((x) => x.toLowerCase() === k.toLowerCase())) { if (S.cp.keys.length >= CP_MAX) S.cp.keys.pop(); S.cp.keys.push(k); } S.cp.tab = "units"; goView("compare"); return; }
  if ((b = t("[data-hsdiff]")) && !b.disabled) { hsDiff(b.dataset.hsdiff); return; }
  if ((b = t("[data-hsback]"))) { hsBack("history_restore", { step: +b.dataset.hsback }, b.dataset.label); return; }
  if ((b = t("[data-hssnap]")) && !b.disabled) { hsBack("history_snapshot_restore", { name: b.dataset.hssnap }, "snapshot " + b.dataset.hssnap); return; }
  if ((b = t("[data-hsdel]"))) { hsDelete(b.dataset.hsdel); return; }
  if ((b = t("[data-pklook]"))) { pkLook({ path: b.dataset.pklook }); return; }
  if ((b = t("[data-pkmerge]"))) { pkLook({ dep: b.dataset.pkmerge }); return; }
  if ((b = t("[data-pkdrop]"))) { pkDrop(b.dataset.pkdrop); return; }
  if ((b = t("[data-pkwhole]"))) { S.pk.whole = b.dataset.pkwhole === "1"; renderMain(); return; }
  if ((b = t("[data-cmo]"))) { openCm("commander", b.dataset.cmo); return; }
  if ((b = t("[data-cma]"))) { openCm("ability", b.dataset.cma); return; }
  if ((b = t("[data-cmtab]"))) { S.cm.tab = b.dataset.cmtab; renderMain(); return; }
  if ((b = t("[data-cmfac]"))) { S.cm.fac = b.dataset.cmfac; renderMain(); return; }
  if ((b = t("[data-cmslot]"))) { S.cm.pick = +b.dataset.cmslot; S.cm.pq = ""; renderMain(); const n = $("#cmpq"); if (n) n.focus(); return; }
  if ((b = t("[data-cmpick]")) && !b.disabled) {
    const C = S.cm, slots = "slots" in C.ed ? [...C.ed.slots] : C.page.slots.map((s) => s.name);
    while (slots.length <= C.pick) slots.push("");
    slots[C.pick] = b.dataset.cmpick; C.ed.slots = slots; C.pick = null; renderMain(); return;
  }
  if ((b = t("[data-cmpart]")) && !b.disabled) { cmPart(b.dataset.cmpart); return; }
  if ((b = t("[data-cmup]"))) { S.up.sel = b.dataset.cmup; goView("upgrades"); return; }
  if ((b = t("[data-tt]"))) { openTt(b.dataset.tt); return; }
  if ((b = t("[data-ttfac]"))) { S.tt.fac = b.dataset.ttfac; renderMain(); return; }
  if ((b = t("[data-ttkind]"))) { S.tt.kind = b.dataset.ttkind; renderMain(); return; }
  if ((b = t("[data-upra-del]"))) { const ra = [...("research_at" in S.up.ed ? S.up.ed.research_at : S.up.page.research_at)]; ra.splice(+b.dataset.upraDel, 1); S.up.ed.research_at = ra; renderMain(); return; }
  if ((b = t("[data-openf]"))) { api("open_folder", null, { path: b.dataset.openf }).catch(fail("Could not open the folder")); return; }
  if ((b = t("[data-links]"))) { showLinks(b.dataset.links); return; }
  if ((b = t("[data-own]"))) { openUnit(b.dataset.own); return; }
  if ((b = t("[data-lib]"))) { selectLib(b.dataset.lib); return; }
  if ((b = t("[data-fac]"))) { S.lib.fac = b.dataset.fac; if (S.lib.every) loadExtra(); renderMain(); return; }
  if ((b = t("[data-cat]"))) { S.lib.closed[b.dataset.cat] = !S.lib.closed[b.dataset.cat]; renderMain(); return; }
  if ((b = t("[data-step]"))) { if (b.disabled) return; S.step = b.dataset.step; S.adv = false; renderAll({ top: true }); return; }
  if ((b = t("[data-wi]"))) { S.wi = +b.dataset.wi; S.modelPick = false; renderMain(); return; }
  if ((b = t("[data-wtab]"))) { S.wtab = b.dataset.wtab; renderMain(); return; }
  if ((b = t("[data-afpart]"))) { S.afPart = b.dataset.afpart; renderMain(); return; }
  if ((b = t("[data-bld]"))) { S.draft.bld = b.dataset.bld; S.draft.slot = null; renderMain(); return; }
  if ((b = t("[data-cell]")) && S.draft && b.tagName === "BUTTON") { S.draft.slot = +b.dataset.cell; renderMain(); return; }
  if ((b = t("[data-reset]")) && !b.disabled) {
    const pid = b.dataset.reset;
    for (const path of [b.dataset.rpath, b.dataset.rpath2].filter(Boolean)) { const f = field(pid, path); if (f) setEdit(pid, f, ""); }
    renderAll();
    return;
  }
  if ((b = t("[data-slot]"))) { soundDlg(+b.dataset.slot); return; }
  if ((b = t("[data-slotreset]"))) { slTry("pick", { slot: S.u.sl[curW().weapon].slots[+b.dataset.slotreset].key, value: null }); return; }
  if ((b = t("[data-repaint]")) && !b.disabled) { slTry("repaint", { slot: S.u.sl[curW().weapon].slots[+b.dataset.repaint].key }); return; }
  if ((b = t("[data-listen]"))) { if (br.audio) br.audio.pause(); br.audio = new Audio("/api/sound?path=" + encodeURIComponent(b.dataset.listen)); br.audio.play().catch(() => toast("err", "Cannot play this sound", "")); return; }
  if ((b = t("[data-model]"))) { S.modelPick = false; slTry("set_model", { name: b.dataset.model }); return; }
  if ((b = t("[data-brf]"))) { br.folder = b.dataset.brf; loadBrowse().catch(() => {}); return; }
  if ((b = t("[data-brplay]"))) { playSound(b.dataset.brplay); return; }
  if ((b = t("[data-brpick]"))) { brPick(b.dataset.brpick); return; }
  if ((b = t("[data-sort]"))) { const c = b.dataset.sort; S.sort = { col: c, dir: S.sort.col === c ? -S.sort.dir : (c === "name" || c === "state" ? 1 : -1) }; renderMain(); return; }
  if ((b = t("[data-ovcat]"))) { S.ovCat = b.dataset.ovcat; renderMain(); return; }
  if ((b = t("[data-open]"))) { S.open = S.open === b.dataset.open ? null : b.dataset.open; S.wi = 0; S.wtab = "stats"; S.adv = false; renderMain({ top: true }); return; }
  if (!(b = t("[data-act]")) || b.disabled) return;
  act(b.dataset.act, b);
});
async function act(a, b) {
  const u = S.u;
  if (a === "new") startNew();
  else if (a === "guide") { S.guided = true; S.step = "base"; renderAll({ top: true }); }
  else if (a === "unguide") { S.guided = false; S.open = null; renderAll({ top: true }); }
  else if (a === "cancel-pick") { S.prefBld = ""; goView("home"); }
  else if (a === "use-base") startNew(S.lib.sel);
  else if (a === "bv-new") { S.prefBld = S.bv.page ? S.bv.page.building.key : ""; startNew(); }
  else if (a === "new-from-cur") { const r = stockRow(u.key) || stockRow(bare(u.data.squad.rel)); if (r) startNew(r); }
  else if (a === "change-game") {
    const g = S.lib.sel;
    if (await ask("Change the game unit itself?", `This changes <b>${esc(g.name || g.squad)}</b> in every match with your mod, and its soldier is shared with other squads. To get a separate unit instead, use "Make a new unit from this".`, "Change it anyway", true)) openUnit(g.squad);
  }
  else if (a === "bb") bbOpen(S.lib.sel.squad);
  else if (a === "go") { S.step = b.dataset.to; S.adv = false; renderAll({ top: true }); }
  else if (a === "save") { await saveAll(); }
  else if (a === "save-next") { if (await saveAll()) { S.step = nextOf(S.step); S.adv = false; renderAll({ top: true }); } }
  else if (a === "discard") {
    if (await ask("Discard unsaved changes?", "Your unsaved changes to " + esc(u.data.name || u.key) + " are lost. Saved values stay, read again from the files.", "Discard")) {
      S.edits = {};
      try { await reloadUnit(); } catch (e) { toast("err", "Could not read the unit again", msgText(e)); }
      renderAll();
    }
  }
  else if (a === "test") runBuild(true);
  else if (a === "build-only") runBuild(false);
  else if (a === "cancel-draft") { S.draft = null; goView("home"); }
  else if (a === "create") createUnit();
  else if (a === "see-base") { S.view = "library"; S.lib.mode = "browse"; renderAll(); selectLib(b.dataset.key); }
  else if (a === "adv") { S.adv = !S.adv; renderMain(); }
  else if (a === "copykey") { const k = S.draft ? S.draft.key : u.key; navigator.clipboard.writeText(k).then(() => toast("ok", "Copied", (k)), () => toast("info", "Key", (k))); }
  else if (a === "model-open") openBlender(u.key);
  else if (a === "settings") settingsDlg();
  else if (a === "chk-run") runCheck();
  else if (a === "unlock-game") { S.u.unlocked = true; renderMain(); }
  else if (a === "outside-reload") {
    S.edits = {}; S.outside = null;
    try { await reloadUnit(); } catch (e) { toast("err", "Could not read the unit again", msgText(e)); }
    renderAll();
  }
  else if (a === "outside-later") { S.outsideSeen = S.outsideNow; S.outside = null; renderMain(); }   // ask again only on a newer change
  else if (a === "chk-unsel") { S.chkSel = null; renderMain(); }
  else if (a === "up-nu") { S.up.nu = { name: "", key: "", keyEdited: false }; renderMain(); const n = $("#nu-up-name"); if (n) n.focus(); }
  else if (a === "up-nu-cancel") { S.up.nu = null; renderMain(); }
  else if (a === "up-create") upCreate();
  else if (a === "up-save") upSave();
  else if (a === "up-undo") { S.up.ed = {}; renderMain(); }
  else if (a === "ab-nu") { S.ab.nu = { name: "", key: "", keyEdited: false }; renderMain(); const n = $("#nu-ab-name"); if (n) n.focus(); }
  else if (a === "ab-nu-cancel") { S.ab.nu = null; renderMain(); }
  else if (a === "ab-create") abCreate();
  else if (a === "ab-save") abSave();
  else if (a === "ab-undo") { S.ab.ed = {}; renderMain(); }
  else if (a === "ab-give-add") {
    const v = ($("#ab-give").value || "").trim().toLowerCase();
    if (!v) return;
    const g = [...("give_to" in S.ab.ed ? S.ab.ed.give_to : S.ab.page.give_to)];
    if (!g.map((x) => x.toLowerCase()).includes(v)) g.push(v);
    S.ab.ed.give_to = g; renderMain();
  }
  else if (a === "up-ra-add") {
    const v = ($("#up-ra").value || "").trim().toLowerCase();
    if (!v) return;
    const ra = [...("research_at" in S.up.ed ? S.up.ed.research_at : S.up.page.research_at)];
    if (!ra.includes(v)) ra.push(v);
    S.up.ed.research_at = ra; renderMain();
  }
  else if (a === "cm-nu") { S.cm.nu = { name: "", key: "", keyEdited: false }; renderMain(); const n = $("#nu-cm-name"); if (n) n.focus(); }
  else if (a === "cm-nu-cancel") { S.cm.nu = null; renderMain(); }
  else if (a === "cm-create") cmCreate();
  else if (a === "cm-save") cmSave();
  else if (a === "cm-undo") { S.cm.ed = {}; S.cm.pick = null; renderMain(); }
  else if (a === "cm-pick-cancel") { S.cm.pick = null; renderMain(); }
  else if (a === "hs-snap") hsSnapshot();
  else if (a === "pk-look") { if (S.pk.path.trim()) pkLook({ path: S.pk.path.trim() }); else toast("err", "No pack file", "Paste the full path of a pack file first."); }
  else if (a === "pk-close") { S.pk.prev = null; S.pk.perr = null; renderMain(); }
  else if (a === "pk-import") pkImport();
  else if (a === "pk-add-dep") pkAddDep();
  else if (a === "pk-export") pkMakePack(false);
  else if (a === "pk-show") api("open_folder", null, { path: S.pk.data.exports }).catch(fail("Could not open the folder"));
  else if (a === "tt-up" && S.tt.page) { S.up.sel = S.tt.page.node.name; goView("upgrades"); }
  else if (a === "wcopy") makeWeaponCopy();
  else if (a === "wstock") weaponToStock();
  else if (a === "mpick") { S.modelPick = !S.modelPick; renderMain(); }
  else if (a === "mstock") { if (await ask("Back to the game gun model?", "The project's gun model stays in the project; this weapon uses the game one again.", "Use the game model")) slTry("model_to_stock", {}); }
  else if (a === "slstock") { if (await ask("All sounds and effects back to the game ones?", "Your picks for this weapon are removed. The gun model stays.", "Back to game")) slTry("gun_to_stock", {}); }
}
async function goView(v) {
  if (S.view === "unit" && v !== "unit" && !(await dropEdits())) return;
  if (v !== "unit") { S.draft = null; }
  S.view = v;
  if (v === "library") S.lib.mode = "browse";
  renderAll({ top: true });
  if (v === "check") runCheck();     // again every visit: the engine answers from its cache when no file changed
  if (v === "buildings") { loadBuildings(); if (S.bv.sel) openBv(S.bv.sel); }
  if (v === "upgrades") { loadUpgrades(); if (S.up.sel) openUp(S.up.sel, true); }
  if (v === "abilities") { loadAbilities(); if (S.ab.sel) openAb(S.ab.sel, true); }
  if (v === "commanders") { loadCommanders(); if (S.cm.sel) openCm(S.cm.kind, S.cm.sel, true); }
  if (v === "tech") { S.tt.list = null; loadTech(); if (S.tt.sel) openTt(S.tt.sel); }   // again every visit: own items change
  if (v === "packs") loadPacks();                                                       // again every visit: new files, own items
  if (v === "compare") { loadCompare(); if (S.cp.tab === "mod") loadBalance(); }        // again every visit: saved values change
  if (v === "history") loadHistory();
  if (v === "ingame") loadIngame();                                                     // again every visit: the .md may change
}
function openBlender(key) {
  api("open_blender", null, key ? { key } : {}).then((r) => toast("info", "Blender", ((r.messages || []).map((m) => m.msg).join(" "))), fail("Blender did not open"));
}
let extraTimer;
function loadExtra() {
  clearTimeout(extraTimer);
  extraTimer = setTimeout(async () => {
    S.lib.extra = null;
    renderMain();
    try { S.lib.extra = (await api("units", { q: S.lib.q, faction: S.lib.fac, all: "1" })).stock; } catch (e) { S.lib.extra = []; toast("err", "No unit list", msgText(e)); }
    if (S.view === "library") renderMain();
  }, 250);
}
/* re-render after an edit; focus goes back to the input the user moved to (Tab) */
function rerenderKeepFocus() {
  setTimeout(() => {
    const a = document.activeElement;
    const sel = a && a.dataset && a.dataset.path ? `[data-pid="${CSS.escape(a.dataset.pid)}"][data-path="${CSS.escape(a.dataset.path)}"]` : a && a.id ? "#" + CSS.escape(a.id) : null;
    renderAll();
    const n = sel && $(sel);
    if (n) { n.focus(); if (n.select && n.tagName === "INPUT") n.select(); }
  }, 0);
}
document.addEventListener("change", (e) => {
  if (e.target.classList.contains("ig-note")) { igSave(e.target.dataset.ck, { note: e.target.value }); return; }
  const i = e.target.closest("[data-path]");
  if (i && i.dataset.pid) {
    const f = field(i.dataset.pid, i.dataset.path);
    if (f) setEdit(i.dataset.pid, f, i.value);
    rerenderKeepFocus();
    return;
  }
  if (e.target.matches("[data-look]")) { changeLook(e.target.value); return; }
  if (e.target.id === "afchg") { S.afChanged = e.target.checked; renderMain(); }
  if (e.target.id === "every") { S.lib.every = e.target.checked; if (S.lib.every) loadExtra(); renderMain(); }
  if (e.target.id === "bv-every") { S.bv.every = e.target.checked; renderMain(); }
  if (e.target.id === "tt-every") { S.tt.every = e.target.checked; renderMain(); }
  if (e.target.id === "up-every") { S.up.every = e.target.checked; renderMain(); }
  if (e.target.id === "ab-every") { S.ab.every = e.target.checked; renderMain(); }
  if (e.target.id === "uab-every" && S.u && S.u.ab) { S.u.ab.every = e.target.checked; renderMain(); }
  if (e.target.id === "uab-on" && S.u && S.u.ab) { S.u.ab.on = e.target.value; renderMain(); }
  if (e.target.id === "ab-on" && S.ab.page) { if (e.target.value === S.ab.page.on) delete S.ab.ed.on; else S.ab.ed.on = e.target.value; renderMain(); }
  if (e.target.dataset.pkh !== undefined && S.pk.prev) { S.pk.how[e.target.dataset.pkh] = e.target.value; renderMain(); return; }
  if (e.target.dataset.pkp !== undefined) { if (e.target.checked) S.pk.picked[e.target.dataset.pkp] = true; else delete S.pk.picked[e.target.dataset.pkp]; renderMain(); return; }
  if (e.target.id === "pk-files") { S.pk.files = e.target.value; return; }
  if (e.target.id === "cp-only") { S.cp.only = e.target.checked; renderMain(); return; }
  const rq = (attr) => e.target.dataset[attr] !== undefined && S.rq.draft ? rqNode(e.target.dataset[attr]) : null;
  let n;
  if ((n = rq("rqk"))) {
    const k = e.target.value;
    if (isGrp({ k }) !== isGrp(n)) { for (const x of Object.keys(n)) delete n[x]; Object.assign(n, isGrp({ k }) ? { kids: [] } : { v: "", count: 1 }); }
    n.k = k;
    if (k === "race" && !RQ_RACES.some(([r]) => r === n.v)) n.v = "soviet";
    if (k === "veterancy" && !(+n.v >= 1 && +n.v <= 5)) n.v = 1;
    if (k === "not" && n.kids.length > 1) n.kids.length = 1;
    S.rq.dirty = true; renderMain(); return;
  }
  if ((n = rq("rqv"))) { n.v = e.target.value.trim(); S.rq.dirty = true; rerenderKeepFocus(); return; }
  if ((n = rq("rqc"))) { n.count = Math.max(1, Math.round(+e.target.value || 1)); S.rq.dirty = true; renderMain(); return; }
  if (e.target.id === "rq-show" && S.rq.draft) { S.rq.draft.show = e.target.value; S.rq.dirty = true; renderMain(); return; }
  if (e.target.id === "rq-keep" && S.rq.draft) { S.rq.draft.keep = e.target.checked; S.rq.dirty = true; renderMain(); return; }
  if (e.target.dataset.upf !== undefined && S.up.page) {
    const path = e.target.dataset.upf, v = e.target.value, p = S.up.page;
    if (path === "name") { if (v === p.name) delete S.up.ed.name; else S.up.ed.name = v; }
    else if (path === "time") { if (v === String(p.time ?? "")) delete S.up.ed.time; else S.up.ed.time = v; }
    else { const r = path.split(".")[1]; S.up.ed.cost = S.up.ed.cost || {}; if (v === String(p.cost[r] ?? "")) delete S.up.ed.cost[r]; else S.up.ed.cost[r] = v; if (!Object.keys(S.up.ed.cost).length) delete S.up.ed.cost; }
    rerenderKeepFocus();
  }
  if (e.target.dataset.abf !== undefined && S.ab.page) {
    const [a, b] = e.target.dataset.abf.split("."), v = e.target.value, p = S.ab.page, E = S.ab.ed;
    if (!b) { if (v === (a === "name" ? p.name : p.description)) delete E[a]; else E[a] = v; }
    else { const own = a === "cost" ? p.cost : p.stats; E[a] = E[a] || {}; if (v === String(own[b] ?? "")) delete E[a][b]; else E[a][b] = v; if (!Object.keys(E[a]).length) delete E[a]; }
    rerenderKeepFocus();
  }
  if (e.target.dataset.cmf !== undefined && S.cm.page) {
    const k = e.target.dataset.cmf, v = e.target.value, p = S.cm.page;
    const was = String((k === "command_points" ? p.points_own : k === "name" ? cmTitle(p) : p[k]) ?? "");
    if (v === was) delete S.cm.ed[k]; else S.cm.ed[k] = v;
    rerenderKeepFocus();
  }
});
document.addEventListener("input", (e) => {
  const keep = (id) => { const pos = e.target.selectionStart; renderMain(); const n = $("#" + id); if (n) { n.focus(); n.setSelectionRange(pos, pos); } };
  if (e.target.id === "q") { S.lib.q = e.target.value; if (S.lib.every) loadExtra(); keep("q"); }
  if (e.target.id === "afq") { S.afQ = e.target.value; keep("afq"); }
  if (e.target.id === "upq") { S.up.q = e.target.value; keep("upq"); }
  if (e.target.id === "abq") { S.ab.q = e.target.value; keep("abq"); }
  if (e.target.id === "uabq" && S.u && S.u.ab) { S.u.ab.q = e.target.value; keep("uabq"); }
  if (e.target.id === "ttq") { S.tt.q = e.target.value; keep("ttq"); }
  if (e.target.id === "cmq") { S.cm.q = e.target.value; keep("cmq"); }
  if (e.target.id === "cmpq") { S.cm.pq = e.target.value; keep("cmpq"); }
  if (e.target.id === "cpq") { S.cp.q = e.target.value; keep("cpq"); }
  if (e.target.id === "hs-name") { S.hs.name = e.target.value; const c = $("[data-act=hs-snap]"); if (c) c.disabled = !S.hs.name.trim(); }
  if (e.target.id === "pk-path") S.pk.path = e.target.value;
  if (e.target.id === "pk-id") S.pk.id = e.target.value.trim();
  if (e.target.id === "pk-version") S.pk.version = e.target.value.trim();
  if (e.target.dataset.pkn !== undefined) S.pk.names[e.target.dataset.pkn] = e.target.value;
  if (e.target.id === "nu-cm-name" && S.cm.nu) {
    const nu = S.cm.nu;
    nu.name = e.target.value;
    if (!nu.keyEdited) { nu.key = nu.name.trim() ? slug(S.st.mod_id + " " + nu.name) : ""; $("#nu-cm-key").value = nu.key; }
    const c = $("[data-act=cm-create]"); if (c) c.disabled = !nu.key;
  }
  if (e.target.id === "nu-cm-key" && S.cm.nu) { S.cm.nu.key = e.target.value.trim(); S.cm.nu.keyEdited = !!S.cm.nu.key; const c = $("[data-act=cm-create]"); if (c) c.disabled = !S.cm.nu.key; }
  if (e.target.dataset.rqv !== undefined && S.rq.draft) { rqNode(e.target.dataset.rqv).v = e.target.value.trim(); if (!S.rq.dirty) { S.rq.dirty = true; } }
  if (e.target.id === "nu-up-name" && S.up.nu) {
    const nu = S.up.nu;
    nu.name = e.target.value;
    if (!nu.keyEdited) { nu.key = nu.name.trim() ? slug(S.st.mod_id + " " + nu.name) : ""; $("#nu-up-key").value = nu.key; }
    const c = $("[data-act=up-create]"); if (c) c.disabled = !nu.key;
  }
  if (e.target.id === "nu-ab-name" && S.ab.nu) {
    const nu = S.ab.nu;
    nu.name = e.target.value;
    if (!nu.keyEdited) { nu.key = nu.name.trim() ? slug(S.st.mod_id + " " + nu.name) : ""; $("#nu-ab-key").value = nu.key; }
    const c = $("[data-act=ab-create]"); if (c) c.disabled = !nu.key;
  }
  if (e.target.id === "nu-ab-key" && S.ab.nu) { S.ab.nu.key = e.target.value.trim(); S.ab.nu.keyEdited = !!S.ab.nu.key; const c = $("[data-act=ab-create]"); if (c) c.disabled = !S.ab.nu.key; }
  if (e.target.id === "nu-up-key" && S.up.nu) { S.up.nu.key = e.target.value.trim(); S.up.nu.keyEdited = !!S.up.nu.key; const c = $("[data-act=up-create]"); if (c) c.disabled = !S.up.nu.key; }
  if (e.target.id === "nu-name") {
    const d = S.draft;
    d.name = e.target.value;
    if (!d.keyEdited) d.key = d.name.trim() ? slug(S.st.mod_id + " " + d.name) : "";   // the mod id keeps it clear of stock names
    $("#nu-key").value = d.key;
    $(".actionbar").outerHTML = actionBar();
    $(".uhead .h1").textContent = d.name || "New unit";
  }
  if (e.target.id === "nu-key") { const d = S.draft; d.key = e.target.value.trim(); d.keyEdited = !!d.key; $(".actionbar").outerHTML = actionBar(); }
});
document.addEventListener("mouseover", (e) => {
  const b = e.target.closest("[data-tip]"), tip = $("#tip");
  if (!b) { tip.hidden = true; return; }
  const pid = b.dataset.tip, f = field(pid, b.dataset.tpath);
  if (!f) return;
  const m = MAIN.get(f.path), f2 = m && m[5] ? field(pid, m[5]) : null;
  const lim = f.min !== null && f.min !== undefined ? `Allowed: ${fmtN(f.min)}${f.max !== null && f.max !== undefined ? " to " + fmtN(f.max) : " or more"}` : "";
  tip.innerHTML = `${esc(f.help || "No help text from the game's templates.")}${lim ? `<span class="lim">${esc(lim)}</span>` : ""}<span class="mono">${esc(f.path)}${f2 ? "<br>" + esc(f2.path) : ""}</span><span class="lim">${pid === "squad" ? (S.u.data.kind === "building" ? "Building" : "Squad") + " table" : pid === "entity" ? "Soldier / vehicle table" : "Weapon " + esc(pid.slice(2))}, in ${esc(bare((part(pid) || {}).file))}</span>`;
  tip.hidden = false;
  const r = b.getBoundingClientRect();
  tip.style.left = Math.max(8, Math.min(r.left, innerWidth - tip.offsetWidth - 12)) + "px";
  tip.style.top = (r.bottom + 6) + "px";
});
$("#projbtn").onclick = (e) => { e.stopPropagation(); projectMenu(); };
$("#sb-last").onclick = () => { $("#output").hidden = !$("#output").hidden; };
$("#sb-folders").onclick = settingsDlg;
$("#b-settings").onclick = settingsDlg;
$("#b-help").onclick = helpDlg;
$("#b-undo").onclick = () => histGo("history_undo");
$("#b-redo").onclick = () => histGo("history_redo");
window.addEventListener("focus", histSoon);
window.addEventListener("focus", () => { if (S.ig.log && S.ig.log.state === "waiting") loadGameLog().then(renderSide); });   // back from the game   // Blender or a hand edit may have changed the recipes meanwhile
$("#out-close").onclick = () => { $("#output").hidden = true; };
$("#out-clear").onclick = () => { S.runs = []; renderAll(); };
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
    e.preventDefault();
    if (S.view === "unit" && S.u && !S.draft && nDirty()) { const a = document.activeElement; if (a && a.dataset && a.dataset.path) a.dispatchEvent(new Event("change", { bubbles: true })); setTimeout(() => saveAll(), 10); }
  }
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); runBuild(true); }
  if ((e.ctrlKey || e.metaKey) && !e.target.closest("input, select, textarea") && !document.querySelector("dialog[open]")) {   // in a text box these keys stay the box's own
    const k = e.key.toLowerCase();
    if (k === "z" && !e.shiftKey) { e.preventDefault(); histGo("history_undo"); }
    if (k === "y" || (k === "z" && e.shiftKey)) { e.preventDefault(); histGo("history_redo"); }
  }
  if (e.key === "/" && !e.target.closest("input, select, textarea") && !document.querySelector("dialog[open]")) {
    e.preventDefault();
    if (S.view !== "library") { goView("library").then(() => { const q = $("#q"); if (q) q.focus(); }); } else $("#q").focus();
  }
  if (e.key === "Escape") closePop();
});
window.addEventListener("beforeunload", (e) => { if (nDirty()) e.preventDefault(); });

