"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

class FakeElement {
  constructor(id = "") {
    this.id = id;
    this.value = "";
    this.hidden = false;
    this.disabled = false;
    this.textContent = "";
    this.innerHTML = "";
    this.title = "";
    this.dataset = {};
    this.children = [];
    this.listeners = {};
  }
  addEventListener(type, callback) {
    (this.listeners[type] ||= []).push(callback);
  }
  async dispatch(type) {
    for (const callback of this.listeners[type] || []) {
      await callback({ target: this });
    }
  }
  append(child) {
    this.children.push(child);
  }
  querySelectorAll(selector) {
    const attribute = selector.match(/\[data-([a-z-]+)\]/)?.[1];
    if (!attribute) return [];
    const output = [];
    for (const match of this.innerHTML.matchAll(/<button\b([^>]*)>/g)) {
      const value = match[1].match(new RegExp("\\bdata-" + attribute + "=[\"']([^\"']*)[\"']"));
      if (!value) continue;
      const button = new FakeElement();
      const key = attribute.replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
      button.dataset[key] = value[1];
      button.disabled = /\sdisabled(?:\s|$)/.test(match[1]);
      output.push(button);
    }
    return output;
  }
}

function summary(activeCount, positionCount = activeCount, diameterCount = activeCount) {
  return {
    active_count: activeCount,
    legacy_count: 0,
    disused_count: 0,
    breakdowns: { type: { underground: activeCount } },
    coverage: [
      { field: "type", label: "Type", count: activeCount, percentage: activeCount ? 100 : 0 },
      { field: "position", label: "Position", count: positionCount, percentage: activeCount ? positionCount / activeCount * 100 : 0 },
      { field: "diameter", label: "Diameter", count: diameterCount, percentage: activeCount ? diameterCount / activeCount * 100 : 0 }
    ],
    quality: {
      missing_coordinates_count: 0,
      missing_type_count: 0,
      nonstandard_type_count: 0,
      missing_position_count: activeCount - positionCount,
      nonstandard_position_count: 0,
      missing_diameter_count: activeCount - diameterCount,
      diameter_unreadable_count: 0,
      ambiguous_diameter_count: 0,
      possible_inch_value_count: 0,
      co_located_group_count: 0,
      co_located_object_count: 0
    }
  };
}

function makeOverview({ regions = [], subregions = [], summaryQuality = {} } = {}) {
  const defaults = [{
    slug: "scotland",
    name: "Scotland",
    code: "TLM",
    status: "ready",
    generated_at: "2026-12-20T10:00:00Z",
    last_attempted_at: "2026-12-20T10:00:00Z",
    refresh_status: "success",
    summary: summary(0)
  }];
  const selected = regions.length ? regions : defaults;
  const total = selected.reduce((sum, region) => sum + (region.summary?.active_count || 0), 0);
  return {
    generated_at: "2026-12-20T10:00:00Z",
    region_count: selected.length,
    ready_region_count: selected.filter(region => region.status === "ready").length,
    subregion_count: subregions.length,
    ready_subregion_count: subregions.filter(item => item.status === "ready").length,
    regions: selected,
    subregions,
    summary: { ...summary(total), active_count: total },
    summary_quality: {
      missing_coordinates_count: 0,
      missing_type_count: 0,
      nonstandard_type_count: 0,
      missing_position_count: 0,
      nonstandard_position_count: 0,
      missing_diameter_count: 0,
      diameter_unreadable_count: 0,
      ambiguous_diameter_count: 0,
      possible_inch_value_count: 0,
      co_located_group_count: 0,
      ...summaryQuality
    }
  };
}

function makeSnapshot(elements, generatedAt = "2026-12-20T10:00:00Z") {
  const active = elements.filter(item => item.status === "active").length;
  return {
    generated_at: generatedAt,
    osm_data_timestamp: generatedAt,
    elements,
    signs: [],
    summary: {
      ...summary(active),
      active_count: active,
      legacy_count: elements.filter(item => item.status === "legacy").length,
      disused_count: elements.filter(item => item.status === "disused").length
    }
  };
}

function activeElement(id, tags = {}) {
  return {
    type: "node",
    id,
    lat: 55.6 + id / 1000000,
    lon: -4.7,
    status: "active",
    tags: {
      emergency: "fire_hydrant",
      "fire_hydrant:type": "underground",
      "fire_hydrant:position": "sidewalk",
      "fire_hydrant:diameter": "100",
      ...tags
    }
  };
}

function createHarness({ overview, responses = {} }) {
  const elements = new Map();
  const markers = [];
  const popups = [];
  const document = {
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, new FakeElement(id));
      return elements.get(id);
    },
    createElement(tag) {
      return new FakeElement(tag);
    }
  };
  document.getElementById("region").value = "uk";
  document.getElementById("subregion").value = "all";
  document.getElementById("region-sort").value = "active";
  document.getElementById("issue-filter").value = "flagged";

  const fetch = async requestedPath => {
    const item = Object.prototype.hasOwnProperty.call(responses, requestedPath)
      ? responses[requestedPath]
      : requestedPath === "data/overview.json"
        ? { status: 200, body: overview }
        : { status: 404, body: {} };
    const status = item.status ?? 200;
    return {
      ok: status >= 200 && status < 300,
      status,
      json: async () => {
        if (item.jsonError) throw new SyntaxError("Invalid JSON");
        return item.body;
      }
    };
  };

  class FakeChart {
    constructor() {}
    destroy() {}
  }

  const mapObject = {
    setView() { return this; },
    remove() {},
    fitBounds() {},
    invalidateSize() {}
  };
  const layer = {
    addTo() { return this; },
    bindPopup(content) {
      popups.push(content);
      return this;
    }
  };
  const L = {
    map: () => mapObject,
    tileLayer: () => layer,
    canvas: () => ({}),
    circleMarker: (coords, options) => {
      markers.push({ coords, options });
      return layer;
    }
  };

  let source = fs.readFileSync(path.join(__dirname, "../site/assets/dashboard.js"), "utf8");
  assert.match(source, /\nstart\(\);\s*$/);
  source = source.replace(/\nstart\(\);\s*$/, "\nglobalThis.__dashboardReady = start();\n");
  const context = {
    document,
    fetch,
    Chart: FakeChart,
    L,
    navigator: {},
    console,
    setTimeout: callback => { callback(); return 1; },
    clearTimeout: () => {},
    Date,
    Intl,
    URL
  };
  vm.createContext(context);
  vm.runInContext(source, context, { filename: "dashboard.js" });
  return {
    ready: context.__dashboardReady,
    markers,
    popups,
    get(id) { return document.getElementById(id); }
  };
}

test("worklist paginates all results and search resets to page one", async () => {
  const items = Array.from({ length: 501 }, (_, index) => activeElement(index + 1));
  const region = {
    slug: "scotland",
    name: "Scotland",
    code: "TLM",
    status: "ready",
    generated_at: "2026-12-20T10:00:00Z",
    refresh_status: "success",
    summary: summary(items.length)
  };
  const h = createHarness({
    overview: makeOverview({ regions: [region] }),
    responses: {
      "data/regions/scotland/snapshot.json": { status: 200, body: makeSnapshot(items) },
      "data/regions/scotland/history.json": { status: 200, body: { records: [] } }
    }
  });
  await h.ready;
  h.get("region").value = "scotland";
  await h.get("region").dispatch("change");
  h.get("issue-filter").value = "all";
  await h.get("issue-filter").dispatch("change");

  assert.equal((h.get("rows").innerHTML.match(/<tr>/g) || []).length, 250);
  assert.match(h.get("pagination-status").textContent, /Page 1 of 3/);
  assert.equal(h.get("rows-pagination").hidden, false);
  assert.equal(h.get("previous-page").disabled, true);
  assert.equal(h.get("next-page").disabled, false);

  await h.get("next-page").dispatch("click");
  assert.equal((h.get("rows").innerHTML.match(/<tr>/g) || []).length, 250);
  assert.match(h.get("pagination-status").textContent, /Page 2 of 3/);

  await h.get("next-page").dispatch("click");
  assert.equal((h.get("rows").innerHTML.match(/<tr>/g) || []).length, 1);
  assert.match(h.get("pagination-status").textContent, /Page 3 of 3/);

  h.get("search").value = "node/1";
  await h.get("search").dispatch("input");
  assert.match(h.get("pagination-status").textContent, /Page 1 of 1/);
  assert.equal(h.get("rows-pagination").hidden, true);
});

test("missing type is exposed as an overview opportunity and register filter", async () => {
  const item = activeElement(1);
  delete item.tags["fire_hydrant:type"];
  const region = {
    slug: "scotland", name: "Scotland", code: "TLM", status: "ready",
    generated_at: "2026-12-20T10:00:00Z", refresh_status: "success", summary: summary(1)
  };
  region.summary.quality.missing_type_count = 1;
  const h = createHarness({
    overview: makeOverview({ regions: [region], summaryQuality: { missing_type_count: 1 } }),
    responses: {
      "data/regions/scotland/snapshot.json": { status: 200, body: makeSnapshot([item]) },
      "data/regions/scotland/history.json": { status: 200, body: { records: [] } }
    }
  });
  await h.ready;
  assert.match(h.get("opportunity-cards").innerHTML, /Missing hydrant type/);
  h.get("region").value = "scotland";
  await h.get("region").dispatch("change");
  h.get("issue-filter").value = "missing_type";
  await h.get("issue-filter").dispatch("change");
  assert.match(h.get("rows").innerHTML, /Missing hydrant type/);
});

test("snapshot HTTP errors for an established area are visible", async () => {
  const region = {
    slug: "scotland", name: "Scotland", code: "TLM", status: "ready",
    generated_at: "2026-12-20T10:00:00Z", refresh_status: "success", summary: summary(1)
  };
  const h = createHarness({
    overview: makeOverview({ regions: [region] }),
    responses: { "data/regions/scotland/snapshot.json": { status: 500, body: {} } }
  });
  await h.ready;
  h.get("region").value = "scotland";
  await h.get("region").dispatch("change");
  assert.match(h.get("updated").textContent, /Could not load data\/regions\/scotland\/snapshot\.json \(500\)/);
  assert.match(h.get("region-refresh").textContent, /could not be loaded/i);
});

test("404 for a never-collected local-authority area is an empty baseline, not an error", async () => {
  const subregion = {
    slug: "north-ayrshire", name: "North Ayrshire", region_slug: "scotland",
    admin_type: "council_area", status: "awaiting_first_refresh",
    generated_at: null, refresh_status: "never_attempted"
  };
  const region = {
    slug: "scotland", name: "Scotland", code: "TLM", status: "ready",
    generated_at: "2026-12-20T10:00:00Z", refresh_status: "success", summary: summary(0)
  };
  const h = createHarness({
    overview: makeOverview({ regions: [region], subregions: [subregion] }),
    responses: {
      "data/regions/scotland/snapshot.json": { status: 200, body: makeSnapshot([]) },
      "data/regions/scotland/history.json": { status: 200, body: { records: [] } }
    }
  });
  await h.ready;
  h.get("region").value = "scotland";
  await h.get("region").dispatch("change");
  h.get("subregion").value = "north-ayrshire";
  await h.get("subregion").dispatch("change");
  assert.match(h.get("history-empty").textContent, /No successful baseline/);
  assert.equal(h.get("region-gps").textContent, "—");
  assert.equal(h.get("region-position").textContent, "—");
  assert.equal(h.get("region-diameter").textContent, "—");
});

test("legacy and disused objects retain status in register and map", async () => {
  const items = [
    activeElement(1),
    { ...activeElement(2), status: "legacy" },
    { ...activeElement(3), status: "disused" }
  ];
  const region = {
    slug: "scotland", name: "Scotland", code: "TLM", status: "ready",
    generated_at: "2026-12-20T10:00:00Z", refresh_status: "success", summary: summary(1)
  };
  const h = createHarness({
    overview: makeOverview({ regions: [region] }),
    responses: {
      "data/regions/scotland/snapshot.json": { status: 200, body: makeSnapshot(items) },
      "data/regions/scotland/history.json": { status: 200, body: { records: [] } }
    }
  });
  await h.ready;
  h.get("region").value = "scotland";
  await h.get("region").dispatch("change");
  h.get("issue-filter").value = "all";
  await h.get("issue-filter").dispatch("change");

  assert.match(h.get("rows").innerHTML, />Active</);
  assert.match(h.get("rows").innerHTML, />Legacy</);
  assert.match(h.get("rows").innerHTML, />Disused</);
  assert.equal(h.markers.length, 3);
  assert.notEqual(h.markers[0].options.fillColor, h.markers[1].options.fillColor);
  assert.notEqual(h.markers[1].options.fillColor, h.markers[2].options.fillColor);
  assert.ok(h.popups.some(popup => popup.includes("Status: Legacy")));
  assert.ok(h.popups.some(popup => popup.includes("Status: Disused")));
});

test("zero-hydrant scopes display not-applicable completeness", async () => {
  const region = {
    slug: "scotland", name: "Scotland", code: "TLM", status: "ready",
    generated_at: "2026-12-20T10:00:00Z", refresh_status: "success", summary: summary(0)
  };
  const h = createHarness({
    overview: makeOverview({ regions: [region] }),
    responses: {
      "data/regions/scotland/snapshot.json": { status: 200, body: makeSnapshot([]) },
      "data/regions/scotland/history.json": { status: 200, body: { records: [] } }
    }
  });
  await h.ready;
  h.get("region").value = "scotland";
  await h.get("region").dispatch("change");
  assert.equal(h.get("stat-two").textContent, "—");
  assert.equal(h.get("stat-three").textContent, "—");
  assert.equal(h.get("stat-four").textContent, "—");
});

test("overview completeness is not applicable for a zero-hydrant area", async () => {
  const empty = {
    slug: "isles-of-scilly", name: "Isles of Scilly", code: "E06000053",
    status: "ready", generated_at: "2026-12-20T10:00:00Z",
    refresh_status: "success", summary: summary(0)
  };
  const h = createHarness({ overview: makeOverview({ regions: [empty] }) });
  await h.ready;
  assert.match(h.get("region-rows").innerHTML, /<td>0<\/td><td>—<\/td><td>—<\/td><td>—<\/td><td>0<\/td>/);
});
