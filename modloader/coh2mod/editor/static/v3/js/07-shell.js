"use strict";
/* ===================== PIPELINE + SIDEBAR + STATUS ===================== */
function renderPipeline() {
  const last = S.runs[0], d = nDirty();
  const eng = S.busy && /uild/.test(S.busy) ? ["var(--brass-2)", "Building..."] : !last ? ["var(--muted)", "No build yet this session"]
    : last.kind === "err" ? ["var(--danger)", "Last build failed"] : ["var(--ok)", "Last build OK, " + last.time];
  const n = S.mine.length;
  $("#pipeline").innerHTML = `
    <button class="pipe" data-pipe="blender" title="Models: make or change a model in Blender (CoH2 Tools add-on). Click: show this project in Blender."><span class="pi">${ic("i-cube")}</span><span><span class="pt"><i>1</i>Blender</span><span class="ps"><span class="dot" style="background:var(--muted)"></span>Open this project</span></span><span class="arrow"></span></button>
    <button class="pipe here" data-pipe="editor" title="You are here: units and stats. Click: mod overview."><span class="pi">${ic("i-gear")}</span><span><span class="pt"><i>2</i>Mod Editor</span><span class="ps"><span class="dot" style="background:${d ? "var(--dirty)" : "var(--ok)"}"></span>${plural(n, "unit")}${d ? ", " + d + " unsaved" : ", all saved"}</span></span><span class="arrow"></span></button>
    <button class="pipe" data-pipe="engine" title="The engine builds the mod. Click: show build results. The play button runs Test in game."><span class="pi">${ic("i-engine")}</span><span><span class="pt"><i>3</i>Engine</span><span class="ps"><span class="dot" style="background:${eng[0]}"></span>${eng[1]}</span></span>
      <span class="btn sm icon ptest" data-pipe="test" title="Test in game (Ctrl+Enter)">${ic("i-play", "fill:currentColor;stroke:none;width:12px")}</span><span class="arrow"></span></button>
    <button class="pipe" data-pipe="launcher" title="Pack the mod for friends, host or join a match. Click: open the launcher."><span class="pi">${ic("i-users")}</span><span><span class="pt"><i>4</i>Launcher</span><span class="ps"><span class="dot" style="background:var(--muted)"></span>Play with a friend</span></span></button>`;
}
function renderSide() {
  const keep = $(".side-list") ? $(".side-list").scrollTop : 0;
  const isNewUnit = (u) => u.mode === "new" && u.kind !== "building";
  const prog = S.mine.filter((u) => isNewUnit(u) && isProgress(u.squad)), fin = S.mine.filter((u) => !prog.includes(u));
  const groups = {};
  for (const u of fin) { const g = u.mode === "stock" ? "Changed game units" : catOf(u); (groups[g] = groups[g] || []).push(u); }
  const order = [...CATS, "Changed game units"];
  const row = (u, sub, extra) => {
    const on = S.view === "unit" && !S.draft && S.u && S.u.key.toLowerCase() === u.squad.toLowerCase();
    const dirty = on && nDirty();
    return `<button class="own-row ${on ? "on" : ""}" data-own="${esc(u.squad)}" title="${esc(u.name || u.squad)} (${esc(u.squad)})">${por(u, "s28")}
      <span class="txt"><b>${esc(u.name || u.squad)}</b><small>${sub}</small>${extra || ""}</span>${dirty ? `<span class="unsaved-dot" title="Unsaved changes"></span>` : ""}</button>`;
  };
  const summ = (u) => {
    const r = ovRow(u.squad);
    if (!r || r.error) return esc(facOf(u.faction).short + (u.kind ? " · " + u.kind : ""));
    const men = r.men ? r.men[0] : 1, mp = r.mp ? r.mp[0] * men : null, fu = r.fu ? r.fu[0] * men : 0;
    return [facOf(u.faction).short, mp !== null ? fmtN(r2(mp)) + " MP" + (fu ? " " + fmtN(r2(fu)) + " FU" : "") : "", r.hp ? fmtN(r.hp[0]) + " HP" : ""].filter(Boolean).map(esc).join(" &middot; ");
  };
  $("#side").innerHTML = `<div class="nav">
      <button class="navi ${S.view === "home" ? "on" : ""}" data-nav="home">${ic("i-list")}Mod overview<span class="n">${S.mine.length}</span></button>
      <button class="navi ${S.view === "library" ? "on" : ""}" data-nav="library">${ic("i-book")}Game unit library<span class="n">${S.stockAll.length}</span></button>
      <button class="navi ${S.view === "buildings" ? "on" : ""}" data-nav="buildings">${ic("i-house")}Buildings</button>
      <button class="navi ${S.view === "upgrades" ? "on" : ""}" data-nav="upgrades">${ic("i-bolt")}Upgrades</button>
      <button class="navi ${S.view === "abilities" ? "on" : ""}" data-nav="abilities">${ic("i-spark")}Abilities</button>
      <button class="navi ${S.view === "commanders" ? "on" : ""}" data-nav="commanders">${ic("i-group")}Commanders</button>
      <button class="navi ${S.view === "tech" ? "on" : ""}" data-nav="tech">${ic("i-target")}Tech tree</button>
      <button class="navi ${S.view === "packs" ? "on" : ""}" data-nav="packs">${ic("i-tag")}Packs</button>
      <button class="navi ${S.view === "compare" ? "on" : ""}" data-nav="compare">${ic("i-columns")}Compare</button>
      <button class="navi ${S.view === "history" ? "on" : ""}" data-nav="history">${ic("i-clock")}History</button>
      <button class="navi ${S.view === "ingame" ? "on" : ""}" data-nav="ingame">${ic("i-play", "fill:currentColor;stroke:none")}In-game checks${S.ig.log && S.ig.log.state === "waiting" ? `<span class="n">${ic("i-spin", "width:12px;height:12px")}</span>` : ""}</button>
      <button class="navi ${S.view === "check" ? "on" : ""}" data-nav="check">${ic("i-flag")}Check mod${S.chk ? `<span class="n ${chkCount("error") ? "bad" : chkCount("warning") ? "warn" : ""}">${chkCount("error") + chkCount("warning") || ic("i-check", "width:12px;height:12px")}</span>` : ""}</button></div>
    <div class="side-list">
      ${prog.length ? `<div class="side-h" style="padding-left:10px">In progress<span class="grow"></span>${prog.length}</div>` + prog.map((u) => row(u, "Next: " + esc(stepLabel(curStep(u.squad))), progDots(u.squad))).join("") : ""}
      <div class="side-h" style="padding-left:10px">${prog.length ? "Finished" : "Your units"}<span class="grow"></span>${fin.length}</div>
      ${fin.length ? order.filter((g) => groups[g]).map((g) => `<div class="grp">${esc(g.toUpperCase())} <span>${groups[g].length}</span></div>` + groups[g].map((u) => row(u, summ(u))).join("")).join("")
        : `<p class="muted" style="padding:4px 10px;font-size:12px">Nothing yet. Make a new unit from a game unit in the library.</p>`}
    </div>
    <div class="side-foot"><button class="btn" data-act="new">${ic("i-plus")}Make a new unit</button></div>`;
  if ($(".side-list")) $(".side-list").scrollTop = keep;
}
function renderStatus() {
  const s = S.settings, sb = $("#sb-folders");
  const ok = s && s.server.ok && s.battleserver.ok;
  sb.className = "sb r " + (ok ? "ok" : "err");
  sb.innerHTML = s ? (ok ? ic("i-check") + "Private server and BattleServer set" : ic("i-alert") + "Set the private server and BattleServer folders") : ic("i-gear") + "Settings";
  const last = S.runs[0], l = $("#sb-last");
  l.className = "sb " + (S.busy ? "busy" : last && last.kind === "err" ? "err" : "ok");
  l.innerHTML = S.busy ? `${ic("i-spin")}${esc(S.busy)}` : !last ? `${ic("i-check")}Ready` : `${ic(last.kind === "err" ? "i-alert" : "i-check")}${esc(last.short)}`;
}
function setBusy(t) { S.busy = t; renderStatus(); renderPipeline(); const p = $("#prog"); if (t && !p) document.body.insertAdjacentHTML("afterbegin", `<div class="progress" id="prog"></div>`); if (!t && p) p.remove(); }

