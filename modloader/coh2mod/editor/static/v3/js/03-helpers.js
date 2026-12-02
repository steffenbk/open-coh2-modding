"use strict";
/* ===================== HELPERS ===================== */
const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ic = (n, st = "") => `<svg class="i" style="${st}"><use href="#${n}"/></svg>`;
const r2 = (v) => +(+v).toFixed(2);
const fmtN = (v) => typeof v === "number" ? (Number.isInteger(v) ? String(v) : String(r2(Number(v.toPrecision(7))))) : String(v ?? "");
const dot = (fac) => `<span class="dot" style="background:${facOf(fac).color}"></span>`;
const por = (u, size) => `<span class="por ${size}" style="--pc:${facOf(u.faction).color}"><svg><use href="#${artOf(u)}"/></svg></span>`;
const plural = (n, one, many) => n + " " + (n === 1 ? one : many || one + "s");
const msgText = (e) => e && e.messages ? e.messages.map((m) => (m.where ? m.where + ": " : "") + m.msg).join("; ") : String(e && e.message || e);
function when(t) {
  if (!t) return "";
  const today = new Date().toISOString().slice(0, 10);
  return t.slice(0, 10) === today ? "today " + t.slice(11) : t;
}

async function api(name, params, body) {
  const url = "/api/" + name + (params ? "?" + new URLSearchParams(params) : "");
  const opts = body === undefined ? {} : { method: "POST", body: JSON.stringify(body),
    headers: { "Content-Type": "application/json", "X-Coh2-Editor": "1" } };
  let data;
  try {
    data = await (await fetch(url, opts)).json();
  } catch (e) {
    const err = new Error("gone");
    err.messages = [{ type: "error", msg: "The editor is not running any more: start Mod Editor.bat again." }];
    throw err;
  }
  if (!data.ok) {
    const err = new Error("api");
    err.messages = data.messages || [{ type: "error", msg: "request refused" }];
    throw err;
  }
  if (body !== undefined) histSoon();
  return data.result;
}
const fail =(title) => (e) => toast("err", title, msgText(e));

/* ---------- fields: saved value = own or stock; an edit is the typed text, null = back to the game value ---------- */
const isNum = (f) => f.type === "float" || f.type === "int";
const saved = (f) => f.own !== null ? f.own : f.stock;
const fmtV = (f, v) => typeof v === "string" ? v : f.type === "float" && typeof v === "number" ? String(Number(v.toPrecision(7))) : String(v ?? "");
function part(pid) {
  if (!S.u) return null;
  if (pid === "squad") return S.u.data.squad;
  if (pid === "entity") return S.u.data.entity;
  const w = S.u.w[pid.slice(2)];
  return w ? w.part : null;
}
const field = (pid, path) => { const p = part(pid); return p ? p.fields.find((f) => f.path === path) || null : null; };
const editsOf = (pid) => S.edits[pid] || {};
const dirtyF = (pid, f) => f.path in editsOf(pid);
function shown(pid, f) {
  const e = editsOf(pid);
  if (f.path in e) return e[f.path] === null ? f.stock : e[f.path];
  return saved(f);
}
function sameAsStock(f, v) {
  if (isNum(f)) return Number(v) === f.stock || fmtV(f, Number(v)) === fmtV(f, f.stock);
  return String(v) === String(f.stock);
}
const ownF = (pid, f) => !sameAsStock(f, shown(pid, f));
const numOf = (pid, f) => Number(shown(pid, f));
function setEdit(pid, f, raw) {
  const t = String(raw).trim(), m = S.edits[pid] || (S.edits[pid] = {});
  if (isNum(f) && t !== "" && !Number.isFinite(Number(t))) { toast("err", "Not a number", `${(f.path)}: "${(raw)}"`); return; }
  if (t === "" || sameAsStock(f, t)) { if (f.own === null) delete m[f.path]; else m[f.path] = null; }
  else if (f.own !== null && t === fmtV(f, f.own)) delete m[f.path];
  else m[f.path] = t;
  if (!Object.keys(m).length) delete S.edits[pid];
}
// same hard rules as the engine's sanity.py (stock never has these; UX audit #9)
const NOT_NEG = /(cost\.(manpower|fuel|munition|popcap|command)|time_seconds|speed_max|damage\.(min|max)|range\.(min|max)|duration\.(min|max)|penetration\.(near|mid|far)|hitpoints)$/i;
const MEN_RE = /unit_list\[\d+\]\.num$/i;
function hardErr(g, x) {
  if (NOT_NEG.test(g.path) && x < 0) return "Cannot be below 0";
  if (MEN_RE.test(g.path) && x < 1) return "A squad needs at least 1 man";
  return "";
}
function badErr(pid, f, f2) {
  if (!isNum(f)) return "";
  const v = numOf(pid, f);
  if (f2 && v > numOf(pid, f2)) return `Min (${fmtN(v)}) is above max (${fmtN(numOf(pid, f2))})`;
  for (const g of f2 ? [f, f2] : [f]) {
    const x = numOf(pid, g);
    if (hardErr(g, x)) return hardErr(g, x);
    if (g.min !== null && g.min !== undefined && x < g.min) return `Must be at least ${fmtN(g.min)}`;
    if (g.max !== null && g.max !== undefined && x > g.max) return `Must be at most ${fmtN(g.max)}`;
    if (g.type === "int" && !Number.isInteger(x)) return "Must be a whole number";
  }
  return "";
}
const nDirty = (pred = () => true) => Object.entries(S.edits).filter(([p]) => pred(p)).reduce((n, [, m]) => n + Object.keys(m).length, 0);
const isWeaponPid = (p) => p.startsWith("w:");
function firstBad() {
  for (const [pid, m] of Object.entries(S.edits)) {
    for (const path of Object.keys(m)) {
      const f = field(pid, path), meta = MAIN.get(path);
      if (!f) continue;
      const pair = meta && meta[5] ? [field(pid, meta[0]), field(pid, meta[5])] : [f, null];
      const err = pair[0] && badErr(pid, pair[0], pair[1]);
      if (err) return { label: meta ? meta[2] : path, err };
    }
  }
  return null;
}

/* rows of the stat cards: one per main stat the part has (a min - max pair is one row) */
function mainRows(pid, groups) {
  const p = part(pid);
  if (!p) return [];
  const out = [];
  for (const m of META) {
    if (groups && !groups.includes(m[1])) continue;
    const f = p.fields.find((x) => x.path === m[0]);
    if (!f || f.readonly) continue;
    out.push({ pid, m, f, f2: m[5] ? p.fields.find((x) => x.path === m[5]) || null : null });
  }
  return out;
}
const readonlyPid = (pid) => isWeaponPid(pid) ? !S.u.w[pid.slice(2)] || S.u.w[pid.slice(2)].readonly : false;

