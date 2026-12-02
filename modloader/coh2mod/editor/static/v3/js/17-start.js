"use strict";
/* ===================== START ===================== */
(async () => {
  renderAll();
  try {
    await loadState();
  } catch (e) {
    toast("err", "The editor did not answer", msgText(e));
    return;
  }
  loadSettings();
  histSoon();
  await refreshLists();
  api("builders").then((b) => { S.builders = b; if (S.view === "library") renderMain(); }, () => { S.builders = []; });   // first time per game version: about 20 s
})();
