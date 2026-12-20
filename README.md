# Fire Hydrant Editathon Dashboard

A community editathon dashboard for improving fire hydrant mapping in OpenStreetMap across the United Kingdom. Its first priority is finding hydrants that are missing from OSM; its second is improving the location and useful details of hydrants already mapped. The intended audience is the wider OSM community, including contributors discovering the project through Reddit. The project is motivated by the value of accurate hydrant data to firefighters.

## Live site

https://moohan.github.io/fire-hydrant-editathon/

## Data and measures

- Active count: `emergency=fire_hydrant`.
- Legacy count: `amenity=fire_hydrant`, kept separate.
- Disused count: `disused:emergency=fire_hydrant`, kept separate.
- Tag completeness: the share of active objects with a value for each tracked attribute.
- Each region has an independent baseline and history. The first successful regional collection establishes that region's baseline, which is preserved on repeat collections within the same day.
- A refresh that returns fewer than half the previously recorded active objects is rejected as a possible incomplete response; the previous successful snapshot is retained.
- The UK overview adds together the latest successful snapshot from each region. Regional refresh timestamps may differ.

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

The regional list follows the 12 UK ITL1 regions. The collector uses the corresponding OpenStreetMap boundary areas as query selectors. Boundary relation identifiers are configuration, not inferred from broad bounding boxes; review them if the regional geography or OSM boundary relations change.

## Dashboard review prompts

The dashboard shows candidates for improving objects already mapped in OSM, not confirmed errors. These checks cannot find hydrants that have never been mapped; those require local knowledge, field surveys or an independent reference source. It highlights missing or unusual type and position values, missing or unclear diameters, possible old-inch values and distinct OSM objects with identical coordinates. It does not automatically modify OSM objects. The type and position checks use the commonly documented values in the [OSM fire hydrant tagging guidance](https://wiki.openstreetmap.org/wiki/Tag:emergency%3Dfire_hydrant). Missing optional values should only be added when they can be observed or reliably sourced.

## Useful hydrant information

Once a hydrant is found, record its location accurately and add details that can be observed or reliably sourced. The OSM point should represent the actual cover or outlet, not the nearby sign. The approved `fire_hydrant:position` values describe whether it is in a road lane, parking area, pavement/sidewalk or green space.

The approved `fire_hydrant:diameter` tag describes the nominal diameter of the underground main feeding the hydrant, not the hydrant coupling. A bare number is interpreted as millimetres; an imperial value should be explicit, for example `4"`. The dashboard shows the original value and a metric equivalent for inch values without rewriting the source tag. Small bare values from 1 to 12 are flagged for human verification because an old-inch value may have lost its unit marker. If no diameter is shown or legible on the plate, use `fire_hydrant:diameter:signed=no` rather than guessing.

On UK yellow H plates, the upper figure is the main diameter in millimetres and the lower figure is the distance to the hydrant in metres, often with a direction arrow. Older plates may use inches and feet. The separate `emergency=fire_hydrant_sign` scheme for mapping sign locations has undefined status in OSM, so the dashboard does not treat it as an established core convention.

## Nearest-hydrant sorting

In a regional register, select **Sort nearest to me** and allow the browser to use your current location. The register sorts its filtered hydrants by straight-line distance, with objects that have no usable coordinates at the end. The distance is calculated locally in the browser; the location is not sent to the project or saved. Use the same button to clear the distance sort and remove the coordinates from the page's in-memory state. The feature requires a secure browser context (the GitHub Pages site uses HTTPS) and location permission.

## Local development

```bash
python -m http.server 8000 --directory site
python scripts/collect_data.py
python scripts/collect_data.py --region yorkshire-and-the-humber
python -m unittest discover -s tests -v
```

Then open http://localhost:8000. The collector uses only the Python standard library.

## Mapping guidance

Use [`emergency=fire_hydrant`](https://wiki.openstreetmap.org/wiki/Tag:emergency%3Dfire_hydrant) and add details only when they can be observed or reliably sourced. See [CONTRIBUTING.md](CONTRIBUTING.md) before editing.

## Repository

[Moohan/fire-hydrant-editathon](https://github.com/Moohan/fire-hydrant-editathon) · MIT licensed code.
