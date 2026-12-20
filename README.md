# Fire Hydrant Editathon Dashboard

A static dashboard for tracking OpenStreetMap fire hydrant mapping across the United Kingdom. It shows regional mapped-object counts, daily change, tag completeness, hydrant types, maps and an inspectable register.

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

This measures what is mapped in OSM; it is not an authoritative hydrant register. Missing OSM objects do not prove that no hydrant exists. Mapper usernames, user IDs and changeset IDs are not retained. OSM data is available under the ODbL; map and data attribution are shown on the dashboard.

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

The dashboard shows candidates for review, not confirmed tagging errors. It highlights missing or unusual type and position values, comment-like diameter values, and distinct OSM objects with identical coordinates. It does not automatically modify OSM objects. The type and position checks use the commonly documented values in the [OSM fire hydrant tagging guidance](https://wiki.openstreetmap.org/wiki/Tag:emergency%3Dfire_hydrant). Missing optional values should only be added when they can be observed or reliably sourced.

## Firefighter-oriented information

The dashboard prioritises information that helps crews find and identify a mapped hydrant:

- **GPS position:** the OSM hydrant point should be placed on the actual cover or outlet, not on the nearby yellow marker plate.
- **Ground position:** use `fire_hydrant:position` to record whether the cover is at the side of a road lane, on the pavement, in a green/verge area or in a parking area.
- **Main diameter:** `fire_hydrant:diameter` is the nominal diameter of the underground water main feeding the hydrant, not the hydrant coupling size. Under OSM's convention, a bare number is millimetres; an imperial value must be explicit, for example `4"`. The dashboard displays the original value and a metric equivalent for inch values, without rewriting the source tag. Small bare values from 1 to 12 are flagged as possible old-inch entries for human verification; they remain interpreted as millimetres under the OSM convention. If no diameter is shown or legible on the plate, use `fire_hydrant:diameter:signed=no` rather than guessing. The tag is documented as an indication that no signed diameter is available.

The lower figure on a UK yellow plate gives the distance from the sign to the hydrant cover, often with a direction arrow. Modern plates generally use metres; older plates may use feet. This offset is distinct from the hydrant's GPS position. OSM has a separate `emergency=fire_hydrant_sign` sign-feature scheme with relative-position fields, but its status is currently undefined; the dashboard explains the offset but does not yet map those sign features separately.
- **Marker offset:** the lower figure on a UK yellow plate is the distance from the plate to the hydrant cover and may be accompanied by an arrow. Modern plates generally use metres; older plates may use feet. Keep this separate from the hydrant's GPS and physical ground-position tag. OSM has a separate `emergency=fire_hydrant_sign` tagging page with sign-position fields, but that tag's status is currently undefined, so the dashboard does not treat it as an established core convention.

These data support finding and identifying mapped hydrants. This dashboard is not an authoritative hydrant register, a guarantee of availability, or a substitute for SFRS operational information. Verify information through the appropriate operational systems.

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
