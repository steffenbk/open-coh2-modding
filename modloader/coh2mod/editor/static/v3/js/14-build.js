"use strict";
/* ===================== BUILD / TEST ===================== */
const runHtml = (r) => `<div class="run-h"><span class="ic">${ic(r.kind === "ok" ? "i-check" : "i-alert")}</span><div><div class="t">${esc(r.title)}</div>${r.sub ? `<div class="muted" style="font-size:12px">${esc(r.sub)}</div>` : ""}</div><time>${esc(r.time)}</time></div>
  ${r.errs && r.errs.length ? `<ul class="errs">${r.errs.map((e) => `<li>${ic("i-alert", "color:var(--danger);width:14px")}<span>${esc(e)}</span></li>`).join("")}</ul>` : ""}
  ${r.detail && r.detail.length ? `<details><summary>Details (${r.detail.length} lines from the engine)</summary><pre>${esc(r.detail.join("\n"))}</pre></details>` : ""}`;
function renderOutput() {
  $("#out-body").innerHTML = S.runs.length ? S.runs.map((r) => `<div class="run ${r.kind}">${runHtml(r)}</div>`).join("") : `<div class="empty"><p>No builds yet in this session.</p></div>`;
}
async function runBuild(play) {
  if (S.busy || S.saving) return;
  const u = S.view === "unit" && S.u && !S.draft ? S.u : null;
  if (nDirty()) {
    if (!u) return;
    if (firstBad()) { toast("err", "Cannot save", "Fix the red field first."); return; }
    if (!(await saveAll())) return;
  }
  const fromStep6 = play && u && showsSteps() && S.step === "test";
  setBusy(play ? "Building, then starting the game..." : "Building the mod...");
  const t = new Date().toTimeString().slice(0, 5);
  try {
    const r = await api(play ? "play" : "build", null, {});
    const msgs = r.messages || [], head = msgs.find((m) => m.type !== "detail");
    S.runs.unshift({ kind: "ok", short: play ? "Game started" : "Build OK", title: head ? head.msg : "Done", time: t, detail: msgs.filter((m) => m.type === "detail").map((m) => m.msg) });
    if (play && u && u.data.mode === "new") {
      const finish = fromStep6 && isProgress(u.key);
      try { S.states = await api("unit_state", null, { key: u.key, tested: true, ...(finish ? { state: "finished" } : {}) }); } catch (e) { /* the build itself worked */ }
      if (finish) { S.guided = false; S.open = null; toast("ok", (u.data.name || u.key) + " is finished", "From now on it opens in its overview. \"Walk through the steps again\" brings the steps back."); }
      else if (fromStep6) { S.guided = false; toast("ok", "Game is starting", "Back in the overview of " + (u.data.name || u.key) + "."); }
      else toast("ok", "Game is starting", (head ? head.msg : ""));
    } else toast("ok", play ? "Game is starting" : "Build OK", (head ? head.msg : ""));
    if (play) loadGameLog().then(renderSide);                                          // the side menu shows the wait
  } catch (e) {
    const ms = e.messages || [];
    S.runs.unshift({ kind: "err", short: (play ? "Test" : "Build") + " failed: " + plural(ms.filter((m) => m.type === "error").length || 1, "problem"), title: (play ? "Test in game" : "Build") + " failed", sub: "Fix what is listed, then try again.", time: t,
      errs: ms.filter((m) => m.type !== "detail").map((m) => (m.where ? m.where + ": " : "") + m.msg), detail: ms.filter((m) => m.type === "detail").map((m) => m.msg) });
    $("#output").hidden = false;
    toast("err", (play ? "Test in game" : "Build") + " failed", "The results panel lists why.");
    if (ms.some((m) => /Settings/.test(m.msg))) settingsDlg();
  } finally {
    setBusy(null);
  }
  renderAll();
}

