# Fire Hydrant Editathon Dashboard

A community editathon dashboard for improving fire hydrant mapping in OpenStreetMap across the United Kingdom. It helps contributors inspect mapped hydrants, improve their locations and add useful details. Finding hydrants that are not yet mapped still depends on local knowledge, field surveys or suitable independent records; the OSM snapshot alone cannot identify omissions. The project is motivated by the value of accurate hydrant data to firefighters.

## Live site

https://moohan.github.io/fire-hydrant-editathon/

## Using the dashboard

- **Explore** is the working view: choose a region or a collected local-authority area, inspect the map, then filter or search the hydrant review list. The list links directly to each OSM object.
- **Progress** contains UK and regional counts, review opportunities, tagging completeness and collection history. These describe mapped OSM data, not real-world hydrant coverage.
- Local-authority areas without a successful snapshot are shown as awaiting data and cannot yet be opened.
- The yellow-plate help explains how to interpret the main diameter and distance-to-cover figures. The mapped hydrant point should be placed on the physical cover or outlet, not the plate.

## Data and measures

- Active count: `emergency=fire_hydrant`.
- Legacy count: `amenity=fire_hydrant`, kept separate.
- Disused count: `disused:emergency=fire_hydrant`, kept separate.
- Tag completeness: the share of active objects with a value for each tracked attribute.
- Each region has an independent baseline and history. The first successful regional collection establishes that region's baseline, which is preserved on repeat collections within the same day.
- A refresh below half the previously recorded active objects (rounded up to a whole hydrant) is rejected as a possible incomplete response; the previous successful snapshot is retained.
- The UK overview adds together the latest successful snapshot from each region. Regional refresh timestamps may differ.
- Coordinate completeness means that a valid latitude/longitude pair is present; it does not verify that the OSM point is accurately positioned on the physical hydrant cover.
- Legacy `amenity=fire_hydrant` and disused `disused:emergency=fire_hydrant` objects remain separate from active hydrants and are visually distinguished in the map and register.

The dashboard measures the hydrants currently mapped in OSM. It cannot calculate how many hydrants are missing, or a real-world coverage percentage, without an independent, sufficiently complete and current reference inventory. A mapped count is not a denominator. The regional comparison and tag-completeness figures describe OSM data only.

Mapper usernames, user IDs and changeset IDs are not retained. OSM data is available under the ODbL; map and data attribution are shown on the dashboard.

## Finding hydrants missing from OSM

Finding unmapped hydrants is the primary goal of the editathon. Potential sources include local knowledge, field surveys, local-authority open data and water-company or fire-service records where they can be shared and used compatibly with OSM's licence.

The Improvement Service publishes [Safety Features – Scotland](https://data.spatialhub.scot/dataset/safety_features-is), an open aggregation of safety-feature locations supplied by participating local authorities, including some fire hydrants. Its coverage is partial and it is not a complete Scottish hydrant inventory. It can help identify candidate omissions in contributing areas, but an unmatched point should be checked before being added to OSM.

SFRS says the most up-to-date Scottish Water public-main and hydrant plans are supplied for requested locations through Scottish Water's nominated third parties; it does not provide a public nationwide download on that page. See [SFRS water planning information](https://www.firescotland.gov.uk/businesses-and-landlords/water-planning-and-building-warrant-information/).

Use external records as leads, not as automatic additions. Check for existing OSM objects, source accuracy and licensing. Any bulk import must be discussed with the local OSM community and follow the [OSM import guidelines](https://wiki.openstreetmap.org/wiki/Import/Guidelines).

## Regional collection

The collector uses the 12 UK ITL1 regions. Each scheduled run requests exactly one region using its OpenStreetMap administrative boundary area. The hourly schedule runs from 05:17 to 16:17 UTC, giving each region one scheduled refresh opportunity per day. A manual all-regions option refreshes all 12 sequentially with a pause between requests.

The scheduler chooses the region with the oldest recorded attempt, not simply the next fixed region. A failed region therefore does not prevent the other regions being attempted. A failed request leaves the previous successful snapshot and history untouched. The next cycle retries it.

Public Overpass instances are queried sequentially with fallback between providers. No parallel requests are made. A successful response must include an OSM data timestamp before it can be stored.

Run one region manually from **Actions → Refresh regional data and deploy dashboard**, choosing a region input. Leave it blank to let the scheduler choose the least recently attempted region. To refresh the full set, run the same workflow with **all_regions** checked; the 12 regions are queried sequentially.

## Hosting and refresh

The site is static and hosted using GitHub Pages. GitHub Actions tests the collector, refreshes one region on each hourly scheduled run, commits the regional data and scheduler state, and deploys the site.

1. In **Settings → Pages**, set **Build and deployment → Source** to **GitHub Actions**.
2. Open **Actions → Refresh regional data and deploy dashboard** and run the workflow manually.
3. Each region establishes its own baseline on its first successful collection.
4. Scheduled refreshes run hourly from 05:17 to 16:17 UTC.

The workflow requires repository permissions `contents: write`, `pages: write` and `id-token: write`.

## Regional boundaries

The geographic hierarchy is:

1. **UK ITL1 region** — the existing 12-region overview and scheduled collection.
2. **Local-authority area** — 361 ONS local-authority areas within their parent ITL1 region.
3. **Hydrant and sign objects** — OSM hydrants remain the primary mapped dataset. Hydrant signs are collected separately and are not counted as hydrants.

The third level uses the terminology and boundaries appropriate to each UK nation: 296 English districts and equivalent authorities (including unitary and metropolitan authorities and London boroughs), 32 Scottish council areas, 22 Welsh principal areas, and 11 Northern Ireland local government districts. English county councils and combined authorities are not additional subregions because they overlap or group the district-level areas.

The catalogue uses the ONS December 2025 Local Authority District geography (361 GSS codes and names) and the ONS LAD-to-ITL1 lookup for parent assignments. ONS boundary geometry is not copied into this repository. OSM administrative relation IDs are matched using `ref:gss` tags where available; the remaining relations are separately identified and recorded with their lookup method. Actual OSM `admin_level` values are retained, rather than assuming one level applies throughout the UK. Some OSM relations carry an `end_date` tag; this is exposed in the catalogue so upcoming boundary changes can be reviewed.

Subregions use their own OSM administrative boundary relation and receive independent snapshots, histories and refresh status. The North Ayrshire relation is 1910014 (Overpass area ID 3601910014). Region and subregion snapshots are kept separate to avoid presenting a whole-country/ITL1 count as if it belonged to one local-authority area.

The scheduled hourly cycle continues to refresh only the 12 ITL1 regions. Local-authority collection is manual and opt-in, so a push or scheduled run does not trigger hundreds of extra Overpass requests. Refresh a single area, all local-authority areas within one ITL1 region, or all 361 areas using the workflow options below.

The 361 OSM relation IDs comprise 341 exact `ref:gss` matches, nine independently identified English district relations checked against their OSM tags, and 11 Northern Ireland district relations checked within the Northern Ireland parent boundary. These methods are recorded in `config.json`. Boundary relation identifiers are configuration, not inferred from broad bounding boxes. Review them when OSM administrative relations or national boundary definitions change.

## Local-authority subregions

The catalogue includes all 361 ONS local-authority areas. The UK-wide category is **local-authority area**; the more precise type is shown for each entry. The `admin_level` field records the level used by its OSM boundary relation and varies by jurisdiction and authority type.

Recommended first collection: refresh Scotland's 32 council areas as a batch. This will create separate baselines and histories for each council area without conflating them with the Scotland ITL1 snapshot.

From **Actions → Refresh regional data and deploy dashboard**:

- Choose a value for **subregions_region** to refresh all local-authority areas within one ITL1 region.
- Enter a slug in **subregion** to refresh one local-authority area (for example, `north-ayrshire`).
- Check **all_subregions** only to run all 361 areas sequentially.

Equivalent local commands:

```bash
python scripts/collect_data.py --subregion north-ayrshire
python scripts/collect_data.py --subregions-for-region scotland
python scripts/collect_data.py --all-subregions
```

Each batch is sequential, pauses between requests, continues after an individual area's failure, rebuilds the overview and reports failures at the end. The previous successful snapshot for a failed area is retained. Successful partial results are committed and deployed before the workflow reports the batch as failed, so the live dashboard can show both updated areas and failures. A full UK run is 361 separate Overpass requests; use a regional batch unless there is a specific reason to refresh the entire catalogue. No local-authority batches are added to the automatic hourly schedule.

## North Ayrshire reference-source pilot

The candidate reference source is North Ayrshire Council's [Fire Hydrants 2026 resource](https://data.spatialhub.scot/dataset/street_furniture-na), listed under the Spatial Hub's *Street Furniture – North Ayrshire* dataset. Do not confuse it with the separate older *Safety Features – North Ayrshire* dataset. The exact resource export, schema, version date, licence, attribution and upstream provenance still need to be confirmed with North Ayrshire Council and the Improvement Service. The Spatial Hub page requires an account to access some resources and its service terms must also be checked.

No council reference features are included in the repository or deployed website. Reference counts, public candidate markers and source-based OSM prefill remain disabled until written reuse and provenance clearance. Do not put source exports, derived candidate files or conflation tables under site/.

Once an export is lawfully available for local comparison, export it as GeoJSON in WGS84/EPSG:4326 and compare it against the separately collected council-area OSM snapshot:

```bash
python scripts/compare_reference.py \
  --reference-file /path/to/authorised-fire-hydrants.geojson \
  --osm-snapshot site/data/subregions/north-ayrshire/snapshot.json \
  --source-version "exact source release or snapshot date"
```

The comparison utility writes only to the git-ignored private-data/ directory when the output path is inside the repository; absolute output paths outside the repository are also allowed. It refuses other repository-local output paths, including the public site. It retains source record IDs and coordinates only, runs maximum-cardinality/minimum-distance one-to-one matching within 30 m, flags possible duplicate reference records within 2 m, and checks for mapped hydrant signs within 15 m. The initial review bands are 0–5 m (probable match), 5–15 m (ambiguous), 15–30 m (offset or multiple-hydrant check), and no match within 30 m (candidate omission). They are starting points for calibration against matched controls, not automatic decisions. Every unmatched record remains a field-survey lead, not a confirmed missing hydrant.

The comparison intentionally does not calculate a coverage percentage. Source completeness, current operational status and asset scope are not yet established. It does not create OSM changesets or enable tag prefill.

## Dashboard review prompts

The dashboard shows candidates for improving objects already mapped in OSM, not confirmed errors. These checks cannot find hydrants that have never been mapped; those require local knowledge, field surveys or an independent reference source. It highlights missing or unusual type and position values, missing or unclear diameters, possible old-inch values and distinct OSM objects with identical coordinates. It does not automatically modify OSM objects. The type and position checks use the commonly documented values in the [OSM fire hydrant tagging guidance](https://wiki.openstreetmap.org/wiki/Tag:emergency%3Dfire_hydrant). Missing optional values should only be added when they can be observed or reliably sourced.

## Useful hydrant information

Once a hydrant is found, record its location accurately and add details that can be observed or reliably sourced. The OSM point should represent the actual cover or outlet, not the nearby sign. The approved `fire_hydrant:position` values describe whether it is in a road lane, parking area, pavement/sidewalk or green space.

The approved `fire_hydrant:diameter` tag describes the nominal diameter of the underground main feeding the hydrant, not the hydrant coupling. A bare number is interpreted as millimetres; an imperial value should be explicit, for example `4"`. The dashboard shows the original value and a metric equivalent for inch values without rewriting the source tag. Small bare values from 1 to 12 are flagged for human verification because an old-inch value may have lost its unit marker. If no diameter is shown or legible on the plate, use `fire_hydrant:diameter:signed=no` rather than guessing.

On UK yellow H plates, the upper figure is the main diameter in millimetres and the lower figure is the distance to the hydrant in metres, often with a direction arrow. Older plates may use inches and feet. The separate `emergency=fire_hydrant_sign` scheme for mapping sign locations has undefined status in OSM, so the dashboard does not treat it as an established core convention.

## Nearest-hydrant sorting

In a regional register, select **Sort nearest to me** and allow the browser to use your current location. The register supports pagination in batches of 250 and shows active, legacy and disused status separately. The register sorts its filtered hydrants by straight-line distance, with objects that have no usable coordinates at the end. The distance is calculated locally in the browser; the location is not sent to the project or saved. Use the same button to clear the distance sort and remove the coordinates from the page's in-memory state. The feature requires a secure browser context (the GitHub Pages site uses HTTPS) and location permission.

## Local development

```bash
python -m http.server 8000 --directory site
python scripts/collect_data.py
python scripts/collect_data.py --region yorkshire-and-the-humber
python scripts/collect_data.py --subregion north-ayrshire
python -m unittest discover -s tests -v
node --check site/assets/dashboard.js
node --test tests/test_dashboard.js
```

Then open http://localhost:8000. The collector uses only the Python standard library.

## Mapping guidance

Use [`emergency=fire_hydrant`](https://wiki.openstreetmap.org/wiki/Tag:emergency%3Dfire_hydrant) and add details only when they can be observed or reliably sourced. See [CONTRIBUTING.md](CONTRIBUTING.md) before editing.

## Repository

[Moohan/fire-hydrant-editathon](https://github.com/Moohan/fire-hydrant-editathon) · MIT licensed code.
