"use strict";
/* ===================== NEW UNIT ===================== */
async function startNew(base) {
  if (!base) { if (!(await dropEdits())) return; S.draft = null; S.view = "library"; S.lib.mode = "pick"; S.lib.sel = null; renderAll(); return; }
  if (!(await dropEdits())) return;
  S.draft = { base, name: "", key: "", keyEdited: false, bld: S.prefBld || base.building || "", slot: null, canName: true };
  S.prefBld = "";
  S.u = null; S.edits = {}; S.view = "unit"; S.step = "name";
  renderAll({ top: true });
  setTimeout(() => { const n = $("#nu-name"); if (n) n.focus(); }, 30);
  api("unit", { key: base.squad }).then((u) => { if (S.draft && S.draft.base === base) { S.draft.canName = u.can_name; if (!u.can_name) S.draft.name = ""; renderMain(); } }, () => {});
}
const slug = (s) => s.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40);
function draftWhy() {
  const d = S.draft;
  if (!d.name.trim() && d.canName !== false) return "Give it a name";
  if (!/^[a-z0-9_-]+$/.test(d.key)) return "Key: a-z, 0-9, _ and - only";
  if (S.mine.some((x) => x.squad.toLowerCase() === d.key) || stockRow(d.key)) return "That key is already used";
  if (!d.bld) return "Pick the building that builds it";
  if (d.slot === null) return "Pick a free cell";
  return "";
}
async function createUnit() {
  const d = S.draft;
  if (draftWhy() || S.busy) return;
  setBusy("Making " + d.key + "...");
  let u;
  try {
    u = await api("new", null, { squad: d.base.squad, key: d.key, name: d.name, building: d.bld, slot: d.slot });
    S.states = await api("unit_state", null, { key: u.key, state: "progress" });
  } catch (e) {
    toast("err", "Not made", msgText(e));
    return;
  } finally {
    setBusy(null);
  }
  S.slotCache = {};
  await refreshLists();
  S.draft = null;
  await openUnit(u.key, { step: "stats" });
  toast("ok", "Made " + (u.name || u.key), (bname(d.bld)) + ", " + cellLabel(d.slot) + ". Now its stats." + (u.note ? " " + (u.note) : ""));
}

