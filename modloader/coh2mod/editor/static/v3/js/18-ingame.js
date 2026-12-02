"use strict";
/* ===================== IN-GAME CHECKS (improvement plan 2026-11-11, Task 6) =====================
   The numbered steps of in-game-checks.md with ok / not ok / a note per step (saved next to it by the editor), and
   what the game's log said after the last Test in game. */
function igLog() {
  const L = S.ig.log;
  if (!L || L.state === "none") return `<p class="muted" style="margin:0">No Test in game from this editor yet. After one, close the game and come back here: the editor reads the game's log for this mod.</p>`;
  if (L.state === "waiting") return `<p class="muted" style="margin:0">${ic("i-spin")} Test in game of ${esc(L.mod)} (${esc(L.since)}): waiting for the game to close.</p>`;
  if (L.state === "never started") return `<p class="muted" style="margin:0">The game did not start within 5 minutes of Test in game, so no log was read.</p>`;
  if (L.state === "failed") return `<div class="banner warn">${ic("i-alert")}<div><b>The game log could not be read</b><p>${esc(L.error)}</p></div></div>`;
  const r = L.report, n = r.lines.length + r.more;
  const bad = !r.fresh || !r.same_mod || !r.archives.length || n;
  return `<p style="margin:0 0 8px"><span class="badge ${bad ? "dirty" : "new"}">${bad ? "Look" : "Clean"}</span> ${esc(r.summary)}</p>
    ${r.lines.length ? `<pre class="mono" style="white-space:pre-wrap;margin:0;max-height:260px;overflow:auto">${r.lines.map(esc).join("\n")}${r.more ? `\n... ${r.more} more` : ""}</pre>` : ""}
    <small class="muted">${esc(r.path)}</small>`;
}
function igStep(st) {
  const on = (v) => st.result === v ? "primary" : "";
  return `<tr><td style="width:28px;vertical-align:top"><b>${st.n}.</b></td>
    <td><div>${esc(st.text)}</div>${st.stale ? `<small class="badge dirty" title="The step text changed after this result was saved">Step changed since</small> ` : ""}${st.at ? `<small class="muted">${esc(st.at)}</small>` : ""}
      <input class="input ig-note" data-ck="${esc(st.id)}" value="${esc(st.note)}" maxlength="2000" placeholder="Note (what you saw)" aria-label="Note for step ${st.n}" style="margin-top:6px;width:100%"></td>
    <td style="text-align:right;white-space:nowrap;vertical-align:top"><button class="btn sm ${on("ok")}" data-ckres="ok" data-ck="${esc(st.id)}">${ic("i-check")}OK</button> <button class="btn sm ${on("not ok")}" data-ckres="not ok" data-ck="${esc(st.id)}">${ic("i-x")}Not OK</button></td></tr>`;
}
function ingameView() {
  const I = S.ig, d = I.data;
  const head = `<div class="ovhead"><div><div class="h1">In-game checks</div><div class="muted">Tick each step as you look at it in the game. Results are saved next to the checks file; nothing to retype in chat.</div></div></div>`;
  const log = `<section class="panel" style="margin-bottom:14px"><div class="panel-h"><span class="gic">${ic("i-flag")}</span><div><h3>Game log after Test in game</h3><small>Lines of warnings.log that name this mod's files or blueprints</small></div></div><div style="padding:12px 14px">${igLog()}</div></section>`;
  if (I.err) return head + log + `<div class="banner warn">${ic("i-alert")}<div><b>Could not read the checks</b><p>${esc(I.err)}</p></div></div>`;
  if (!d) return head + log + `<p class="muted">${ic("i-spin")} Reading...</p>`;
  if (!d.file) return head + log + `<div class="banner">${ic("i-info")}<div><b>No in-game-checks.md</b><p>Looked in ${esc(d.searched)} and the three folders above it.</p></div></div>`;
  const all = d.sections.flatMap((s) => s.steps), done = all.filter((s) => s.result).length;
  const sec = (s) => `<section class="panel" style="margin-bottom:14px"><div class="panel-h"><span class="gic">${ic("i-list")}</span><div><h3>${esc(s.title)}</h3><small>${plural(s.steps.filter((x) => x.result).length, "step")} of ${s.steps.length} ticked</small></div></div>
    ${s.intro.length ? `<div style="padding:8px 14px 0">${s.intro.map((l) => `<p class="muted" style="margin:0 0 4px">${esc(l)}</p>`).join("")}</div>` : ""}
    ${s.steps.length ? `<table class="t"><tbody>${s.steps.map(igStep).join("")}</tbody></table>` : `<p class="muted" style="padding:12px 14px;margin:0">No numbered steps.</p>`}</section>`;
  return head + log + `<p class="muted" style="margin:0 0 10px">${done} of ${all.length} steps ticked &middot; <span class="mono">${esc(d.file)}</span></p>` +
    (d.intro.length ? `<div class="banner" style="margin-bottom:14px">${ic("i-info")}<div>${d.intro.map((l) => `<p>${esc(l)}</p>`).join("")}</div></div>` : "") +
    d.sections.map(sec).join("");
}
async function loadIngame() {
  S.ig.err = null;
  try { S.ig.data = await api("checks"); } catch (e) { S.ig.err = msgText(e); S.ig.data = null; }
  await loadGameLog();
  if (S.view === "ingame") renderMain();
}
async function loadGameLog() {
  const was = S.ig.log && S.ig.log.state;
  try { S.ig.log = await api("game_log"); } catch (e) { return; }
  if (was === "waiting" && S.ig.log.state === "done") toast("info", "Game log read", S.ig.log.report.summary);
  if (S.view === "ingame" && was !== S.ig.log.state) renderMain();
}
async function igSave(id, patch) {
  const st = S.ig.data && S.ig.data.sections.flatMap((s) => s.steps).find((x) => x.id === id);
  if (!st || S.ig.busy) return;
  const body = { id, result: st.result, note: st.note, ...patch };
  if ("result" in patch && patch.result === st.result) body.result = "";        // a second click on the same button clears it
  S.ig.busy = true;
  try { S.ig.data = await api("save_check", null, body); } catch (e) { toast("err", "Not saved", msgText(e)); }
  S.ig.busy = false;
  if (S.view === "ingame") renderMain();
}
