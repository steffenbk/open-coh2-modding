"use strict";
const $ = (s) => document.querySelector(s);
let state = null;
let busy = false;

function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids) if (k !== null && k !== undefined) e.append(k);   // strings become text, never HTML
  return e;
}

function showMessages(list) {
  const box = $("#messages");
  box.replaceChildren(...list.map((m) => el("li", { class: m.type || "progress" }, m.msg)));
  box.hidden = list.length === 0;
}

async function api(name, body) {
  const opts = body === undefined ? {} : { method: "POST", body: JSON.stringify(body),
    headers: { "Content-Type": "application/json", "X-Coh2-Editor": "1" } };
  let data;
  try {
    data = await (await fetch("/api/" + name, opts)).json();
  } catch (e) {
    showMessages([{ type: "error", msg: "the launcher is not running any more (start coh2mod.exe again)" }]);
    throw e;
  }
  if (!data.ok) {
    showMessages(data.messages || [{ type: "error", msg: "request refused" }]);
    throw new Error("api");
  }
  return data.result;
}

// One page action at a time; every button is a no-op while another call runs.
async function act(label, fn) {
  if (busy) return;
  busy = true;
  showMessages([{ type: "progress", msg: label + "..." }]);
  try {
    await fn();
  } catch (e) {
    return;                                     // api() already showed why
  } finally {
    busy = false;
  }
}

function pickedMod() {
  const r = document.querySelector("input[name=mod]:checked");
  if (!r) {
    showMessages([{ type: "error", msg: "pick a mod first" }]);
    throw new Error("no mod");
  }
  return r.value;
}

function render(st) {
  const picked = document.querySelector("input[name=mod]:checked");
  // keep the picked mod across a reload; a new game folder without it picks the first mod
  const keep = picked && st.mods.some((m) => m.id === picked.value) ? picked.value : null;
  state = st;
  $("#version").textContent = "v" + st.version;
  $("#game").textContent = st.game || "not found - type the folder below";
  const ld = st.loader;
  $("#loader").textContent = !ld ? "" : !ld.installed ? "Mod loader: not installed in this game folder"
    : ld.same === false ? "Mod loader: installed, but a different version than this package"
    : "Mod loader: installed";
  $("#install-box").hidden = !st.package;
  if (st.package) {
    $("#package").textContent = st.package.mod + " " + (st.package.version || "") + " - fingerprint " + st.package.fingerprint;
  }
  $("#mods").replaceChildren(...(st.mods.length ? st.mods.map((m, i) => el("li", null, el("label", null,
    el("input", { type: "radio", name: "mod", value: m.id, checked: (keep ? m.id === keep : i === 0) }),
    " " + m.name + " " + m.version, el("span", { class: "meta" }, m.id + " - " + m.fingerprint.slice(0, 8)))))
    : [el("li", { class: "muted" }, st.game ? "no mods in ModLoader\\mods" : "set the game folder first")]));
  if (!$("#join-ip").value && st.join_ip) $("#join-ip").value = st.join_ip;
  $("#host-box").hidden = !st.host;
  if (st.host) {
    const sel = $("#host-ip");
    const was = sel.value || st.host.ip;
    sel.replaceChildren(...st.host.ips.map((r) => el("option", { value: r.ip, selected: r.ip === was }, r.ip + " (" + r.adapter + ")")));
    $("#host-cert").textContent = st.host.cert_short;
    $("#firewall").textContent = st.host.firewall;
  }
}

async function load() {
  render(await api("state"));
}

$("#set-game").addEventListener("click", () => act("Setting the game folder", async () => {
  render(await api("set_game", { dir: $("#game-dir").value }));
  showMessages([]);
}));

$("#install").addEventListener("click", () => act("Installing", async () => {
  let res = await api("install", { replace: false });
  if (res.confirm) {
    if (!confirm(res.confirm)) return showMessages([{ type: "progress", msg: "install cancelled" }]);
    res = await api("install", { replace: true });
  }
  await load();
  const msgs = [{ type: "progress", msg: "installed " + res.mod + (res.replaced ? " (replaced the old one)" : "") }];
  if (res.backup) msgs.push({ type: "progress", msg: "the old version.dll is kept as " + res.backup });
  showMessages(msgs);
}));

$("#join").addEventListener("click", () => act("Joining", async () => {
  const body = { ip: $("#join-ip").value, mod: pickedMod() };
  let res = await api("join", body);
  if (res.confirm_cert) {
    if (!confirm("Host certificate " + res.confirm_cert + " - is it the same as on the host's page?")) {
      return showMessages([{ type: "progress", msg: "join cancelled - nothing was changed" }]);
    }
    res = await api("join", { ...body, sha: res.cert_sha });
  }
  $("#join-result").textContent = "Host certificate " + res.cert_short + ". The game is starting.";
  showMessages([]);
}));

$("#host").addEventListener("click", () => act("Hosting", async () => {
  const res = await api("host", { ip: $("#host-ip").value, mod: pickedMod() });
  if (res.restart) {
    $("#restart").hidden = false;
    return showMessages([{ type: "progress", msg: "the private server runs with old settings - press Restart server, then Host again" }]);
  }
  $("#restart").hidden = true;
  $("#friend").textContent = res.friend;
  $("#friend-box").hidden = false;
  showMessages([{ type: "progress", msg: "server and game are starting" }]);
}));

$("#restart").addEventListener("click", () => act("Restarting the private server", async () => {
  await api("restart_server", {});
  $("#restart").hidden = true;
  showMessages([{ type: "progress", msg: "private server restarted - press Host" }]);
}));

$("#pack").addEventListener("click", () => act("Packing (this can take a minute)", async () => {
  const res = await api("pack", { mod: pickedMod() });
  $("#pack-result").textContent = res.zip;
  showMessages([{ type: "progress", msg: "player zip written - send it to your friend" }]);
}));

for (const b of document.querySelectorAll("button.copy")) {
  b.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText($("#" + b.dataset.for).textContent);
      showMessages([{ type: "progress", msg: "copied" }]);
    } catch (e) {
      showMessages([{ type: "error", msg: "copy failed - select the text and press Ctrl+C" }]);
    }
  });
}

$("#quit").addEventListener("click", () => act("Stopping", async () => {
  await api("bye", {});
  showMessages([{ type: "progress", msg: "launcher stopped; close this tab" }]);
}));

load().catch(() => {});
