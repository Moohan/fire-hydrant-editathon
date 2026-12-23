"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

const ROOT = path.resolve(__dirname, "..");
const HTML = fs.readFileSync(path.join(ROOT, "site", "index.html"), "utf8");
const SCRIPT = fs.readFileSync(path.join(ROOT, "site", "assets", "dashboard.js"), "utf8");

class FakeElement {
  constructor(id = "") {
    this.id = id;
    this.value = ({
      region: "uk",
      subregion: "all",
      "region-sort": "active",
      "issue-filter": "flagged",
      search: "",
    })[id] ?? "";
    this.hidden = ["region-detail", "subregion-control", "subregion-panel", "reference-source-panel", "history-empty"].includes(id);
    this.disabled = false;
    this.attributes = {};
    this.textContent = "";
    this.title = "";
    this.innerHTML = "";
    this.listeners = {};
    this.dataset = {};
    this.style = {};
    this.children = [];
  }

  addEventListener(name, callback) {
    (this.listeners[name] ||= []).push(callback);
  }

  setAttribute(name, value) {
    this.attributes[name] = String(value);
  }

  async dispatch(name) {
    const results = (this.listeners[name] || []).map(callback => callback({ target: this }));
    await Promise.all(results);
  }

  append(child) {
    this.children.push(child);
  }

  querySelectorAll(selector) {
    const patterns = {
      "button[data-issue]": /data-issue="([^"]+)"/g,
      "button[data-region]": /data-region='([^']+)'/g,
      "button[data-subregion]": /data-subregion='([^']+)'/g,
    };
    const pattern = patterns[selector];
    if (!pattern) return [];
    const output = [];
    for (const match of this.innerHTML.matchAll(pattern)) {
      const button = new FakeElement();
      if (selector === "button[data-issue]") button.dataset.issue = match[1];
      if (selector === "button[data-region]") button.dataset.region = match[1];
      if (selector === "button[data-subregion]") button.dataset.subregion = match[1];
      output.push(button);
    }
    return output;
  }
}

class FakeDocument {
  constructor(html) {
    this.elements = new Map();
    for (const match of html.matchAll(/\bid="([^"]+)"/g)) {
      this.elements.set(match[1], new FakeElement(match[1]));
    }
  }

  getElementById(id) {
    if (!this.elements.has(id)) this.elements.set(id, new FakeElement(id));
    return this.elements.get(id);
  }

  createElement(tagName) {
    return new FakeElement(tagName);
  }
}

const tick = async () => {
  for (let i = 0; i < 8; i += 1) await Promise.resolve();
  await new Promise(resolve => setImmediate(resolve));
};

function summary(activeCount, positionCount = activeCount, diameterCount = activeCount) {
  return {
    active_count: activeCount,
    legacy_count: 0,
    disused_count: 0,
    breakdowns: { type: { underground: activeCount } },
    coverage: [
      { field: "position", label: "Position", count: positionCount, percentage: activeCount ? positionCount * 100 / activeCount : 0 },
      { field: "diameter", label: "Diameter", count: diameterCount, percentage: activeCount ? diameterCount * 100 / activeCount : 0 },
    ],
  };
}

function element(id, status = "active", tags = {}) {
  return {
    type: "node",
    id,
    lat: 55 + id / 100000,
    lon: -4.7,
    status,
    tags: { "fire_hydrant:position": "sidewalk", "fire_hydrant:diameter": "100", ...tags },
  };
}

function overviewFor(region = {}) {
  const base = {
    slug: "scotland",
    name: "Scotland",
    status: "ready",
    generated_at: "2026-12-20T12:00:00Z",
    last_attempted_at: "2026-12-20T12:00:00Z",
    refresh_status: "success",
    history_points: 1,
    summary: {
      active_count: 1,
      quality: {
        missing_coordinates_count: 0,
        missing_type_count: 0,
        missing_position_count: 0,
        missing_diameter_count: 0,
        diameter_unreadable_count: 0,
        nonstandard_type_count: 0,
        nonstandard_position_count: 0,
        ambiguous_diameter_count: 0,
        possible_inch_value_count: 0,
        co_located_group_count: 0,
        co_located_object_count: 0,
      },
      coverage: [
        { field: "position", count: 1, percentage: 100 },
        { field: "diameter", count: 1, percentage: 100 },
      ],
    },
    ...region,
  };
  return {
    generated_at: "2026-12-20T12:00:00Z",
    region_count: 1,
    ready_region_count: base.status === "ready" ? 1 : 0,
    summary: summary(1),
    summary_quality: {},
    regions: [base],
    subregions: [],
  };
}

async function bootDashboard({ overview, snapshot, history, failures = {} }) {
  const document = new FakeDocument(HTML);
  const markerStyles = [];
  const markerPopups = [];
  const routes = new Map([
    ["data/overview.json", { status: 200, body: overview }],
  ]);
  if (snapshot !== undefined) routes.set("data/regions/scotland/snapshot.json", { status: 200, body: snapshot });
  if (history !== undefined) routes.set("data/regions/scotland/history.json", { status: 200, body: history });

  const fetch = async url => {
    const failure = failures[url];
    if (failure) return { ok: false, status: failure };
    const route = routes.get(url);
    if (!route) return { ok: false, status: 404 };
    if (route.status !== 200) return { ok: false, status: route.status };
    return { ok: true, status: 200, json: async () => route.body };
  };

  const fakeMap = {
    setView() { return this; },
    fitBounds() { return this; },
    remove() {},
    invalidateSize() {},
  };
  const L = {
    map: () => fakeMap,
    tileLayer: () => ({ addTo() {} }),
    canvas: () => ({}),
    circleMarker: (_coords, options) => {
      markerStyles.push(options);
      return {
        addTo() { return this; },
        bindPopup(content) { markerPopups.push(content); return this; },
      };
    },
  };
  class FakeChart {
    constructor(_element, config) { this.config = config; }
    destroy() {}
  }

  const context = {
    document,
    fetch,
    Chart: FakeChart,
    L,
    navigator: { geolocation: null },
    console: { log() {}, warn() {}, error() {} },
    setTimeout() {},
    clearTimeout() {},
    Date,
    Math,
    Number,
    String,
    JSON,
    Set,
    Map,
    Object,
    Array,
    encodeURIComponent,
  };
  vm.runInNewContext(SCRIPT, context, { filename: "dashboard.js" });
  await tick();
  return {
    document,
    markerStyles,
    markerPopups,
    async selectScotland() {
      const region = document.getElementById("region");
      region.value = "scotland";
      await region.dispatch("change");
      await tick();
    },
  };
}

test("the hydrant register paginates beyond the first 250 matches", async () => {
  const elements = Array.from({ length: 300 }, (_, index) => element(index + 1, "active", {
    emergency: "fire_hydrant",
  }));
  const dashboard = await bootDashboard({
    overview: overviewFor(),
    snapshot: {
      scope: "region",
      generated_at: "2026-12-20T12:00:00Z",
      osm_data_timestamp: "2026-12-20T11:59:00Z",
      summary: summary(300),
      elements,
      signs: [],
    },
    history: { records: [{ date: "2026-12-20", active_count: 300, is_baseline: true }] },
  });
  await dashboard.selectScotland();

  const { document } = dashboard;
  const rows = document.getElementById("rows");
  const countRows = () => (rows.innerHTML.match(/<tr>/g) || []).length;
  assert.equal(countRows(), 250);
  assert.equal(document.getElementById("load-more").hidden, false);
  assert.match(document.getElementById("queue-status").textContent, /250 of 300/);

  await document.getElementById("load-more").dispatch("click");
  assert.equal(countRows(), 300);
  assert.equal(document.getElementById("load-more").hidden, true);
  assert.match(document.getElementById("queue-status").textContent, /300 of 300/);
});

test("missing hydrant type is an independently filterable review prompt", async () => {
  assert.match(HTML, /<option value="missing_type">Missing hydrant type<\/option>/);
  const elements = [
    element(1, "active", { emergency: "fire_hydrant" }),
    element(2, "active", { emergency: "fire_hydrant", "fire_hydrant:type": "underground" }),
  ];
  const dashboard = await bootDashboard({
    overview: overviewFor(),
    snapshot: {
      scope: "region",
      generated_at: "2026-12-20T12:00:00Z",
      osm_data_timestamp: "2026-12-20T11:59:00Z",
      summary: summary(2),
      elements,
      signs: [],
    },
    history: { records: [{ date: "2026-12-20", active_count: 2, is_baseline: true }] },
  });
  await dashboard.selectScotland();

  const filter = dashboard.document.getElementById("issue-filter");
  filter.value = "missing_type";
  await filter.dispatch("change");
  const rows = dashboard.document.getElementById("rows").innerHTML;
  assert.match(rows, /node\/1/);
  assert.doesNotMatch(rows, /node\/2/);
  assert.match(rows, /Missing hydrant type/);
});

test("the register and map distinguish active, legacy and disused objects", async () => {
  const elements = [
    element(1, "active", { emergency: "fire_hydrant", "fire_hydrant:type": "underground" }),
    element(2, "legacy", { amenity: "fire_hydrant", "fire_hydrant:type": "pillar" }),
    element(3, "disused", { "disused:emergency": "fire_hydrant", "fire_hydrant:type": "wall" }),
  ];
  const dashboard = await bootDashboard({
    overview: overviewFor(),
    snapshot: {
      scope: "region",
      generated_at: "2026-12-20T12:00:00Z",
      osm_data_timestamp: "2026-12-20T11:59:00Z",
      summary: summary(1),
      elements,
      signs: [],
    },
    history: { records: [{ date: "2026-12-20", active_count: 1, is_baseline: true }] },
  });
  dashboard.document.getElementById("issue-filter").value = "all";
  await dashboard.selectScotland();

  const rows = dashboard.document.getElementById("rows").innerHTML;
  assert.match(rows, /Active/);
  assert.match(rows, /Legacy tag/);
  assert.match(rows, /Disused/);
  assert.equal(dashboard.markerStyles.length, 3);
  assert.equal(new Set(dashboard.markerStyles.map(style => style.fillColor)).size, 3);
  assert.ok(dashboard.markerStyles.find(style => style.dashArray));
  assert.ok(dashboard.markerPopups.some(popup => popup.includes("Legacy tag")));
  assert.ok(dashboard.markerPopups.some(popup => popup.includes("Disused")));
});

test("an expected missing first snapshot is shown as awaiting collection", async () => {
  const overview = overviewFor({
    status: "awaiting_first_refresh",
    generated_at: null,
    refresh_status: "never_attempted",
    last_attempted_at: null,
    history_points: 0,
  });
  const dashboard = await bootDashboard({ overview });
  await dashboard.selectScotland();

  assert.match(dashboard.document.getElementById("region-refresh").textContent, /No successful snapshot yet/);
  assert.doesNotMatch(dashboard.document.getElementById("region-refresh").textContent, /Could not load/);
});

test("a missing snapshot marked ready in the overview is reported as a data error", async () => {
  const overview = overviewFor();
  const dashboard = await bootDashboard({
    overview,
    failures: { "data/regions/scotland/snapshot.json": 404 },
  });
  await dashboard.selectScotland();

  assert.match(dashboard.document.getElementById("region-refresh").textContent, /Could not load the expected snapshot or history/);
  assert.match(dashboard.document.getElementById("rows").innerHTML, /Data could not be loaded/);
  assert.match(dashboard.document.getElementById("stat-one").textContent, /—/);
});

test("a ready snapshot with missing history is reported as a data error", async () => {
  const dashboard = await bootDashboard({
    overview: overviewFor(),
    snapshot: {
      scope: "region",
      generated_at: "2026-12-20T12:00:00Z",
      osm_data_timestamp: "2026-12-20T11:59:00Z",
      summary: summary(1),
      elements: [element(1, "active", { emergency: "fire_hydrant", "fire_hydrant:type": "underground" })],
      signs: [],
    },
    failures: { "data/regions/scotland/history.json": 404 },
  });
  await dashboard.selectScotland();

  assert.match(dashboard.document.getElementById("region-refresh").textContent, /Could not load the expected snapshot or history/);
  assert.match(dashboard.document.getElementById("rows").innerHTML, /Data could not be loaded/);
});

test("the dashboard opens on Explore with a regional chooser and keeps Progress separate", async () => {
  const dashboard = await bootDashboard({ overview: overviewFor() });
  const { document } = dashboard;
  assert.equal(document.getElementById("explore-view").hidden, false);
  assert.equal(document.getElementById("progress-view").hidden, true);
  assert.equal(document.getElementById("explore-landing").hidden, false);
  assert.match(document.getElementById("region-picker").innerHTML, /Scotland/);
  assert.equal(document.getElementById("nav-explore").attributes["aria-pressed"], "true");
  await document.getElementById("nav-progress").dispatch("click");
  assert.equal(document.getElementById("progress-view").hidden, false);
  assert.equal(document.getElementById("uk-overview").hidden, false);
  assert.equal(document.getElementById("nav-progress").attributes["aria-pressed"], "true");
});

test("Progress follows the selected area while Explore retains the map and register", async () => {
  const dashboard = await bootDashboard({
    overview: overviewFor(),
    snapshot: {
      scope: "region",
      generated_at: "2026-12-20T12:00:00Z",
      osm_data_timestamp: "2026-12-20T11:59:00Z",
      summary: summary(1),
      elements: [element(1, "active", { emergency: "fire_hydrant" })],
      signs: [],
    },
    history: { records: [{ date: "2026-12-20", active_count: 1, is_baseline: true }] },
  });
  await dashboard.selectScotland();
  const { document } = dashboard;
  assert.equal(document.getElementById("region-detail").hidden, false);
  await document.getElementById("nav-progress").dispatch("click");
  assert.equal(document.getElementById("region-progress").hidden, false);
  assert.equal(document.getElementById("uk-overview").hidden, true);
  assert.match(document.getElementById("progress-title").textContent, /Scotland/);
  await document.getElementById("nav-explore").dispatch("click");
  assert.equal(document.getElementById("region-detail").hidden, false);
  assert.equal(document.getElementById("explore-view").hidden, false);
});

test("contributors can return from a selected area to the region chooser", async () => {
  const dashboard = await bootDashboard({ overview: overviewFor() });
  await dashboard.selectScotland();
  const { document } = dashboard;
  await document.getElementById("back-to-areas").dispatch("click");
  assert.equal(document.getElementById("region").value, "");
  assert.equal(document.getElementById("explore-landing").hidden, false);
  assert.equal(document.getElementById("region-detail").hidden, true);
});

test("regions with no active hydrants show not applicable rather than zero-percent completeness", async () => {
  const overview = overviewFor({
    summary: { ...summary(0), quality: {} },
  });
  const dashboard = await bootDashboard({
    overview,
    snapshot: {
      scope: "region",
      generated_at: "2026-12-20T12:00:00Z",
      osm_data_timestamp: "2026-12-20T11:59:00Z",
      summary: summary(0, 0, 0),
      elements: [],
      signs: [],
    },
    history: { records: [{ date: "2026-12-20", active_count: 0, is_baseline: true }] },
  });
  await dashboard.selectScotland();

  assert.equal(dashboard.document.getElementById("stat-two").textContent, "—");
  assert.equal(dashboard.document.getElementById("stat-three").textContent, "—");
  assert.equal(dashboard.document.getElementById("stat-four").textContent, "—");
  assert.doesNotMatch(dashboard.document.getElementById("region-rows").innerHTML, /0\.0%/);
});
