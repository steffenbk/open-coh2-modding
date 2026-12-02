"use strict";
/* ===================== SAVE ===================== */
async function saveAll() {
  if (S.saving || !nDirty()) return !nDirty();
  const bad = firstBad();
  if (bad) { toast("err", "Cannot save", (bad.label + ": " + bad.err)); return false; }
  S.saving = true;
  renderBarOnly();
  const key = S.u.key, n = nDirty();
  let ok = true;
  try {
    for (const pid of ["squad", "entity"]) {
      if (!S.edits[pid]) continue;
      const p = part(pid);
      const fresh = await api("save", null, { key, part: pid, changes: S.edits[pid], etag: S.etags[p.file] });
      S.u.data = fresh;
      mergeEtags(fresh.etags);
      delete S.edits[pid];
    }
    for (const pid of Object.keys(S.edits).filter(isWeaponPid)) {
      const name = pid.slice(2);
      const fresh = await api("save_weapon", null, { key, weapon: name, changes: S.edits[pid], etags: S.etags });
      S.u.w[name] = fresh;
      mergeEtags(fresh.etags);
      delete S.edits[pid];
    }
  } catch (e) {
    ok = false;
    const disk = (e.messages || []).some((m) => /changed on disk/i.test(m.msg));
    toast("err", "Not saved", msgText(e) + (disk ? ". A file was changed outside the editor: Discard reads it again (your edits here are lost)." : ""));
  } finally {
    S.saving = false;
  }
  try {
    await reloadUnit();                               // a first weapon save adds links to the soldier/vehicle
  } catch (e) { /* the toast above already says what failed */ }
  if (ok) {
    toast("ok", "Saved " + (S.u.data.name || key), plural(n, "change") + " in " + (bare(S.u.data.squad.file)) + ". Test in game builds them in.");
    if (!mineRow(key)) await refreshLists(); else refreshLists();
  }
  renderAll();
  return ok;
}

