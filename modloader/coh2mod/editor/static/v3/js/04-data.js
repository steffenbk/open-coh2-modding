"use strict";
/* ===================== DATA LOADING ===================== */
async function loadState() {
  S.st = await api("state");
  $("#proj-name").textContent = S.st.mod_id;
  $("#sb-project").textContent = S.st.project;
  $("#sb-project").title = S.st.project;
  $("#sb-version").textContent = "Editor " + S.st.version;
  if (S.st.warning) toast("info", "Note", (S.st.warning));
}
async function loadLists() {
  const [u, states] = await Promise.all([api("units", { all: "" }), api("unit_states")]);
  S.mine = u.mine;
  S.stockAll = u.stock;
  S.states = states;
  renderAll();
  S.ov = await api("overview");
  renderAll();
}
const refreshLists = () => loadLists().catch(fail("Could not read the unit list"));
async function loadSettings() {
  try { S.settings = await api("settings"); } catch (e) { S.settings = null; }
  renderStatus();
}
const mineRow = (key) => S.mine.find((x) => x.squad.toLowerCase() === String(key).toLowerCase());
const stockRow = (key) => S.stockAll.find((x) => x.squad.toLowerCase() === String(key).toLowerCase());
const ovRow = (key) => (S.ov || []).find((x) => x.key.toLowerCase() === String(key).toLowerCase());
const isProgress = (key) => (S.states[key] || {}).state === "progress";
const mergeEtags = (t) => Object.assign(S.etags, t || {});

async function fetchUnit(key) {
  const data = await api("unit", { key });
  const etags = { ...data.etags }, w = {};
  let weapons = null;
  if (data.kind !== "building" && data.entity) {
    weapons = await api("weapons", { key });
    for (const g of weapons.weapons) {
      w[g.weapon] = await api("weapon", { key, weapon: g.weapon });
      Object.assign(etags, w[g.weapon].etags);
    }
  }
  return { data, weapons, w, etags };
}

async function openUnit(key, opts = {}) {
  if (!(await dropEdits())) return;
  setBusy("Opening " + key + "...");
  let got;
  try {
    got = await fetchUnit(key);
  } catch (e) {
    toast("err", "Could not open " + (key), msgText(e));
    return;
  } finally {
    setBusy(null);
  }
  const row = mineRow(key) || stockRow(key) || { squad: key, name: got.data.name, faction: got.data.faction, kind: got.data.kind || "" };
  S.u = { key: got.data.key, row, data: got.data, weapons: got.weapons, w: got.w, sl: {} };
  S.etags = got.etags;
  S.edits = {};
  S.outside = null;
  S.draft = null;
  S.view = "unit";
  S.guided = !!opts.guided;
  S.open = opts.open || null;
  S.wi = 0; S.wtab = "stats"; S.modelPick = false; S.adv = false; S.afPart = "squad"; S.afQ = "";
  S.step = opts.step || (showsSteps() ? curStep(S.u.key) : "stats");
  renderAll({ top: true });
}

async function reloadUnit() {
  const got = await fetchUnit(S.u.key);
  S.u.data = got.data; S.u.weapons = got.weapons; S.u.w = got.w; S.u.sl = {};
  S.etags = got.etags;
  S.outside = null;
  S.u.ab = null;
}

async function dropEdits() {
  if (!nDirty()) return true;
  if (!(await ask("Drop the unsaved changes?", "Your unsaved changes to " + esc(S.u.data.name || S.u.key) + " are lost. Saved values stay.", "Drop them"))) return false;
  S.edits = {};
  return true;
}

