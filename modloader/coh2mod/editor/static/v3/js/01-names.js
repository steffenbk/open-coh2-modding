"use strict";
/* CoH2 Mod Editor, v3 page (editor expansion spec section 9; design docs\superpowers\specs\editor-redesign\mockup-v3.html
   and notes.md). Plain JS on the editor's /api routes. Markup is built as strings: every value from the server goes
   through esc(). Unsaved edits live only for the open unit (S.edits by part); Save writes per file: squad,
   soldier/vehicle, then each weapon copy, carrying the newest version (etag) of every file it read. */

/* ===================== names the catalog does not have ===================== */
const FACTIONS = {
  soviet: { short: "SOV", name: "Soviet Union", color: "var(--sov)", hc: "rgba(184,50,42,.22)" },
  german: { short: "OST", name: "Ostheer", color: "var(--ost)", hc: "rgba(111,130,150,.2)" },
  west_german: { short: "OKW", name: "Oberkommando West", color: "var(--okw)", hc: "rgba(160,124,60,.2)" },
  aef: { short: "USF", name: "US Forces", color: "var(--usf)", hc: "rgba(95,138,60,.22)" },
  british: { short: "UKF", name: "British Forces", color: "var(--ukf)", hc: "rgba(180,154,82,.2)" },
};
const facOf = (f) => FACTIONS[f] || { short: String(f || "-").slice(0, 3).toUpperCase(), name: f || "No faction", color: "var(--line-3)", hc: "transparent" };
const BUILDINGS = {
  hq_mp: "Regimental Field Headquarters", barracks_mp: "Special Rifle Command", weapon_support_center_mp: "Support Weapon Kampaneya",
  motorpool_mp: "Tankoviy Battalion Command", tank_depot_mp: "Mechanized Armor Kampaneya",
  german_hq_mp: "Ostheer Headquarters", bereich_festung_mp: "Kampfgruppe Kompanie", dolch_aktionen_mp: "Leichte Mechanisierte Kompanie",
  hintere_panzerwerk_mp: "Panzer Kompanie", schweres_kriegswerk_mp: "Sturm Armoured Kompanie",
  west_german_hq_mp: "Kampfgruppe Headquarters", infantry_support_mp: "Mechanized Regiment HQ", heavy_armor_support_mp: "Schwerer Panzer HQ",
  rifle_command_mp: "Rifle Company HQ", company_weapons_pool_mp: "Weapon Support Company",
  british_hq_truck_mp: "Platoon Command Post", british_building_1_mp: "Company Command Post", british_building_2_mp: "Battalion Command Post",
};
const pretty = (k) => String(k || "").replace(/_mp$/i, "").replace(/[_-]+/g, " ").trim().replace(/^./, (c) => c.toUpperCase());
const ownBld = (b) => (S.mine || []).find((u) => u.kind === "building" && u.squad.toLowerCase() === String(b).toLowerCase());
const bname = (b) => b ? BUILDINGS[String(b).toLowerCase()] || (ownBld(b) || {}).name || pretty(b) : "";
const TANKISH = /Tank|Panzer|Panther|Tiger|StuG|Assault Gun|SU-|IS-2|ISU|KV-|Centaur|Churchill|Cromwell|Comet|Sherman|Jackson|Hellcat|Pershing|Stuart|Puma|Ostwind|Brummbar|Elefant|Jagd|Hetzer|Luchs|Firefly|Achilles|Valentine|Wirbelwind/;
const catOf = (u) => u.kind === "building" ? "Buildings" : u.kind === "soldier" ? "Infantry" : u.kind === "team weapon" ? "Team weapons"
  : u.kind === "vehicle" ? (TANKISH.test(u.name || "") ? "Tanks" : "Vehicles") : "Other";
const CATS = ["Infantry", "Team weapons", "Vehicles", "Tanks", "Other", "Buildings"];
const artOf = (u) => u.kind === "building" ? "art-bunker" : u.kind === "soldier" ? "art-soldier" : u.kind === "team weapon" ? "art-gun"
  : catOf(u) === "Tanks" ? "art-tank" : "art-truck";
const sname = (key) => (S.stockAll.find((x) => x.squad.toLowerCase() === String(key).toLowerCase()) || {}).name || pretty(key);
const bare = (ref) => String(ref || "").replace(/\//g, "\\").split("\\").pop().replace(/\.rgd$/i, "");

/* Main stats: [path, card group, label, hint, unit, second path of a min - max pair]. Paths as in fields.py COMMON. */
const COST = "cost_ext.time_cost.cost.";
const MEN = "squad_loadout_ext.unit_list[0].num", MPP = COST + "manpower", FUP = COST + "fuel", POP = COST + "popcap",
  BTP = "cost_ext.time_cost.time_seconds", HPP = "health_ext.hitpoints", SPP = "moving_ext.speed_max";
const META = [
  [MEN, "squad", "Men per squad", "Soldiers the squad starts with", "men"],
  [MPP, "cost", "Manpower", "", "MP"], [FUP, "cost", "Fuel", "", "FU"], [COST + "munition", "cost", "Munitions", "", "MU"],
  [POP, "cost", "Popcap", "", "pop"], [BTP, "cost", "Build time", "", "s"],
  [HPP, "durability", "Hitpoints", "", "HP"], [SPP, "movement", "Top speed", "", "m/s"],
  ["hold_ext.num_squad_slots", "garrison", "Squads held", "Squads that fit inside", "squads"],
  ["hold_ext.num_slots", "garrison", "Soldiers held", "Soldiers that fit inside", "men"],
  ["weapon_bag.damage.min", "firepower", "Damage per hit", "Random between min and max", "", "weapon_bag.damage.max"],
  ["weapon_bag.penetration.mid", "firepower", "Penetration (mid range)", "Against armour", ""],
  ["weapon_bag.range.max", "reach", "Max range", "", "m"],
  ["weapon_bag.accuracy.mid", "reach", "Accuracy (mid range)", "Chance to hit, 0 to 1", ""],
  ["weapon_bag.cooldown.duration.min", "rate", "Time between shots", "Min - max", "s", "weapon_bag.cooldown.duration.max"],
  ["weapon_bag.reload.duration.min", "rate", "Reload time", "Min - max", "s", "weapon_bag.reload.duration.max"],
];
const MAIN = new Map(META.flatMap((m) => [[m[0], m], ...(m[5] ? [[m[5], m]] : [])]));
const GROUPS = {
  squad: ["Squad", "i-group", "The group as a whole"], cost: ["Cost", "i-coin", "What the player pays"],
  durability: ["Durability", "i-heart", "How much it takes"], movement: ["Movement", "i-boot", "How fast it gets there"],
  garrison: ["Garrison", "i-house", "Who fits inside"], firepower: ["Firepower", "i-bolt", "How hard it hits"],
  reach: ["Range & accuracy", "i-target", "How far and how often it hits"], rate: ["Rate of fire", "i-timer", "How often it shoots"],
};
const STEPS = [["base", "Base"], ["name", "Name and build menu"], ["stats", "Stats"], ["weapons", "Weapons"], ["model", "Model"], ["test", "Test in game"]];

