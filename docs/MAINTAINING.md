# Maintaining the dashboard

This document covers data collection, deployment and source handling for maintainers. For mapper-facing guidance, see the [main README](../README.md) and [CONTRIBUTING.md](../CONTRIBUTING.md).

## Data model

The site is a static GitHub Pages dashboard. Its data is generated from OpenStreetMap snapshots:

- Active hydrants: `emergency=fire_hydrant`.
- Legacy hydrants: `amenity=fire_hydrant`, shown separately.
- Disused hydrants: `disused:emergency=fire_hydrant`, shown separately.
- Hydrant signs are collected separately and are not included in hydrant counts.

The overview combines the latest successful snapshot for each of the 12 UK ITL1 regions. Snapshots are collected at different times. Every region and local-authority area has its own baseline and history.

Tag completeness is the proportion of active mapped objects with a value for a tracked attribute. Coordinate completeness only confirms that a valid coordinate pair exists; it does not check positional accuracy. The dashboard cannot estimate missing hydrants or real-world coverage without an independent, sufficiently complete and current inventory.

## Geographic coverage

The dashboard supports two collection levels:

1. 12 UK ITL1 regions.
2. 361 local-authority areas: 296 in England, 32 Scottish council areas, 22 Welsh principal areas and 11 Northern Ireland local government districts.

The local-authority catalogue uses ONS December 2025 geography and the ONS LAD-to-ITL1 lookup. ONS boundary geometry is not copied into the repository. OSM relation IDs are matched using `ref:gss` tags where available; fallback relation IDs are recorded in `config.json`. Actual OSM `admin_level` values are retained because they vary between jurisdictions and authority types. Review relation IDs when OSM administrative boundaries change.

Region and local-authority snapshots are deliberately separate. A regional count must not be presented as the count for an individual council area.

## Scheduled collection

The `.github/workflows/deploy.yml` workflow runs the regional collector hourly from 05:17 to 16:17 UTC. It selects the region with the oldest recorded attempt, so a failed area is retried on a later cycle.

Requests are made sequentially, using configured Overpass providers with fallback. No parallel queries are made. A successful response must include an OSM data timestamp. A refresh below 50% of the previous active count is rejected as a possible incomplete response; the last successful snapshot is retained.

The workflow commits successful data and scheduler state, then deploys the static site. A partial collection failure does not discard successful results: those results are published, and the workflow reports failure at the end so affected areas can be retried.

## Manual collection

Open **Actions → Refresh regional data and deploy dashboard → Run workflow**.

- Leave **region** as `auto` to choose the least recently attempted region, or select one region.
- Select **all_regions** to refresh the 12 ITL1 regions sequentially.
- Select **subregions_region** to refresh every local-authority area within one ITL1 region.
- Enter a local-authority slug in **subregion** to refresh one area, for example `north-ayrshire`.
- Select **all_subregions** only for a deliberate UK-wide refresh of all 361 areas.

Regional commands:

```bash
python scripts/collect_data.py
python scripts/collect_data.py --region scotland
python scripts/collect_data.py --all-regions
```

Local-authority commands:

```bash
python scripts/collect_data.py --subregion north-ayrshire
python scripts/collect_data.py --subregions-for-region scotland
python scripts/collect_data.py --all-subregions
```

Local-authority batches are opt-in and are not part of the hourly schedule. They run sequentially, pause between requests and continue after individual failures. A successful partial batch is saved and can be deployed while the workflow reports failures. Prefer a single area or a regional batch before considering all 361 areas.

## Reference datasets

The priority for the editathon is to find hydrants missing from OSM. Potential leads include local knowledge, field surveys, local-authority open data and water-provider or fire-service records where reuse is permitted.

The Improvement Service publishes [Safety Features – Scotland](https://data.spatialhub.scot/dataset/safety_features-is), an aggregation of safety-feature locations supplied by participating local authorities. It includes some fire hydrants, but coverage is partial and it is not a complete Scottish hydrant inventory. An unmatched point is a survey lead, not proof that an OSM hydrant is missing.

The [SFRS water-planning information](https://www.firescotland.gov.uk/businesses-and-landlords/water-planning-and-building-warrant-information/) describes how Scottish Water public-main and hydrant plans can be supplied for requested locations through nominated third parties; it is not a public nationwide download.

The North Ayrshire reference-source pilot concerns the separate [Street Furniture – North Ayrshire dataset](https://data.spatialhub.scot/dataset/street_furniture-na), which lists a Fire Hydrants 2026 resource. Do not confuse it with the older Safety Features dataset. Confirm the exact resource export, schema, date, licence, attribution and provenance with the council and Improvement Service before reuse.

No council reference features, source exports, derived candidates or conflation tables belong in this repository or under `site/`. Reference counts, public candidate markers and source-based OSM prefill remain disabled until written reuse and provenance clearance is established.

For an authorised local comparison, export the reference records as GeoJSON in WGS84/EPSG:4326 and compare them with a council-area snapshot:

```bash
python scripts/compare_reference.py \
  --reference-file /path/to/authorised-fire-hydrants.geojson \
  --osm-snapshot site/data/subregions/north-ayrshire/snapshot.json \
  --source-version "exact source release or snapshot date"
```

The comparison utility writes repository-local outputs only to the git-ignored `private-data/` directory; absolute output paths outside the repository are also allowed. It refuses other repository-local output paths, including the public site. It performs one-to-one matching within 30 m, flags possible duplicate reference records within 2 m and checks for mapped hydrant signs within 15 m. The initial review bands (0–5 m, 5–15 m, 15–30 m and no match within 30 m) are prompts for human review, not automatic decisions. It does not calculate coverage, create OSM changesets or enable tag prefill.

## Mapping details

Map the physical hydrant cover or outlet, not its nearby sign. The `fire_hydrant:diameter` value describes the nominal diameter of the water main feeding an underground hydrant, not the coupling. A bare number is interpreted as millimetres; imperial values should be explicit, for example `4"`. The dashboard displays the original value and a metric equivalent for inch values without rewriting the OSM tag. Small bare values from 1 to 12 are flagged for human verification because an older imperial value may have lost its unit. If no diameter is shown or legible, use `fire_hydrant:diameter:signed=no` rather than guessing.

The commonly used yellow H-plate convention shows the main diameter above and distance to the hydrant below, often with a direction arrow. Older plates may use inches and feet. The separate `emergency=fire_hydrant_sign` tagging scheme has undefined status in OSM and is not treated as an established core convention by the dashboard.

The Explore view identifies potential improvements to mapped objects: missing or unusual type and position values, missing or unclear diameters, possible old-inch values and distinct objects at identical coordinates. These are review prompts, not confirmed errors. Missing optional values should only be added when observed or reliably sourced.

The nearest-hydrant sort uses the browser's location permission and calculates straight-line distance locally. Location data is not sent to the project or saved. It requires HTTPS and a user action.

## Local development and checks

```bash
python -m http.server 8000 --directory site
python scripts/collect_data.py --region scotland
python -m unittest discover -s tests -v
node --check site/assets/dashboard.js
node --test tests/test_dashboard.js
```

The collector uses the Python standard library. The workflow runs the same tests and JavaScript checks before changes are deployed.

GitHub Pages must use **Settings → Pages → Build and deployment → GitHub Actions**. The deploy workflow requires `contents: write`, `pages: write` and `id-token: write` permissions.
