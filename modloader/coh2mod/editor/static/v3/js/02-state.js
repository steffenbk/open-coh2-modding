"use strict";
/* ===================== STATE ===================== */
const S = {
  st: null, view: "home", mine: [], stockAll: [], ov: null, states: {}, settings: null, builders: null,
  lib: { q: "", fac: "", every: false, extra: null, sel: null, detail: null, mode: "browse", closed: {} },
  u: null,            // open unit: {key, row, data: /api/unit, weapons: /api/weapons, w: {weapon: /api/weapon}, sl: {weapon: sound_look}}
  edits: {}, etags: {}, step: "stats", guided: false, open: null, wi: 0, wtab: "stats", modelPick: false,
  adv: false, afPart: "squad", afQ: "", afChanged: false,
  draft: null, slotCache: {}, bldCache: {}, prefBld: "",
  bv: { list: null, err: null, fac: "", every: false, sel: "", page: null, perr: null },
  runs: [], busy: null, saving: false, sort: { col: "name", dir: 1 }, ovCat: "",
  chk: null, chkErr: null, chkBusy: false, chkSel: null,   // Check mod view: /api/check, the picked /api/links
  rq: { key: null },  // requirements of the open unit / upgrade: {key, data: /api/requires, draft, dirty, busy, err}
  names: null,        // /api/tech_names for the pickers (false while loading)
  owners: {},         // /api/upgrade_owners: upgrade name -> player / self / entity_in_squad / "" (null while asked)
  up: { list: null, err: null, q: "", fac: "", every: false, sel: "", page: null, perr: null, ed: {}, nu: null, busy: false },
  ab: { list: null, err: null, q: "", fac: "", every: false, sel: "", page: null, perr: null, ed: {}, nu: null, busy: false },
  tt: { list: null, names: null, err: null, q: "", fac: "", kind: "", every: false, sel: "", page: null, perr: null },   // tech tree view
  cm: { list: null, err: null, tab: "commanders", q: "", fac: "", sel: "", kind: "", page: null, perr: null, ed: {}, nu: null, busy: false, pick: null, pq: "" },   // commanders view
  pk: { data: null, err: null, whole: true, picked: {}, id: "", version: "", path: "", done: null, busy: false, prev: null, perr: null, how: {}, names: {}, files: "subfolder" },   // packs view
  cp: { keys: [], data: null, err: null, q: "", tab: "units", only: false, bal: null, berr: null },   // compare view
  hist: null,         // /api/history_state for the Undo / Redo buttons
  hs: { data: null, err: null, open: "", files: null, name: "", busy: false },
  ig: { data: null, err: null, log: null, busy: false },   // in-game checks view: /api/checks, /api/game_log   // history view; open = "step:id" / "snap:name" whose diff shows
};

