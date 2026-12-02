"use strict";
/* ===================== STEPS ===================== */
function showsSteps() {
  if (S.draft) return true;
  const u = S.u;
  return !!u && u.data.mode === "new" && u.data.kind !== "building" && (isProgress(u.key) || S.guided);
}
function progressOf(key) {
  const st = S.states[key] || {};
  if (S.u && !S.draft && S.u.key === key) {
    return { statsDirty: nDirty((p) => !isWeaponPid(p)), wDirty: nDirty(isWeaponPid), statsChanged: statChanges(),
      copies: S.u.weapons ? S.u.weapons.weapons.filter((g) => g.copy).length : 0, blender: !!S.u.data.blender_asset, tested: st.tested };
  }
  const r = ovRow(key) || {};
  return { statsDirty: 0, wDirty: 0, statsChanged: r.stats_changed || 0, copies: r.copies || 0, blender: !!r.blender, tested: st.tested };
}
/* saved stat changes of the open unit's squad + soldier/vehicle; a link to the unit's own weapon/item/upgrade copy is
   written by the editor, not a stat change */
function linkKeys() {
  const out = new Set();
  for (const g of wgroups()) {
    if (g.copy) out.add(g.copy.toLowerCase());
    for (const r of g.items || []) for (const k of [r.upgrade_copy, ...Object.values(r.item_copies || {})]) if (k) out.add(k.toLowerCase());
  }
  return out;
}
function statChanges() {
  const links = linkKeys();
  return [S.u.data.squad, S.u.data.entity].filter(Boolean)
    .reduce((n, p) => n + p.fields.filter((f) => f.own !== null && !links.has(String(f.own).toLowerCase())).length, 0);
}
function stepState(key, id) {
  if (S.draft) {
    if (id === "base") return ["done", "Copy of " + S.draft.base.name];
    if (id === "name") return ["todo", "Name, key, cell"];
    return ["locked", "After the unit is made"];
  }
  const p = progressOf(key);
  const u = S.u && S.u.key === key ? S.u.data : null, row = mineRow(key) || {};
  switch (id) {
    case "base": return ["done", "Copy of " + baseName(key)];
    case "name": {
      const at = u ? u.build_at : null;
      return ["done", at ? `${bname(bare(at.building))}, ${cellLabel(at.slot)}` : row.building ? bname(row.building) : "Made"];
    }
    case "stats": return p.statsDirty ? ["unsaved", p.statsDirty + " unsaved"] : p.statsChanged ? ["done", p.statsChanged + " changed"] : ["todo", "Cost, health, speed..."];
    case "weapons": return p.wDirty ? ["unsaved", p.wDirty + " unsaved"] : p.copies ? ["done", p.copies + " own " + (p.copies > 1 ? "copies" : "copy")] : ["todo", "Damage, range, sound, look"];
    case "model": return p.blender ? ["done", "From Blender"] : ["opt", "Optional: new model"];
    case "test": return p.statsDirty || p.wDirty ? ["todo", "Save first"] : p.tested ? ["done", "Tested " + when(p.tested)] : ["todo", "Build and start CoH2"];
  }
  return ["todo", ""];
}
function curStep(key) {
  const s = STEPS.find(([id]) => ["unsaved", "todo"].includes(stepState(key, id)[0]));
  return s ? s[0] : "test";
}
const stepLabel = (id) => (STEPS.find((s) => s[0] === id) || ["", ""])[1];
const nextOf = (id) => { const i = STEPS.findIndex((s) => s[0] === id); return STEPS[i + 1] ? STEPS[i + 1][0] : null; };
function baseName(key) {
  const u = S.u && S.u.key === key ? S.u.data : null;
  const src = u ? bare(u.squad.rel) : (mineRow(key) || {}).squad;
  const r = src && stockRow(src);
  return r ? r.name || r.squad : pretty(src || key);
}
const progDots = (key) => `<span class="mini-prog">${STEPS.map(([id]) => { const st = stepState(key, id)[0];
  return `<i class="${st === "done" ? "d" : st === "unsaved" ? "u" : st === "opt" ? "o" : ""}"></i>`; }).join("")}</span>`;

