# Contributing

This project measures what is present in OpenStreetMap; it does not define local fire-service standards. Add only information that can be observed or sourced reliably. Do not guess technical specifications.

## Mapping basics

Use `emergency=fire_hydrant` for a fire hydrant. The [OpenStreetMap fire-hydrant tagging guide](https://wiki.openstreetmap.org/wiki/Tag:emergency%3Dfire_hydrant) describes useful additional tags:

- `fire_hydrant:type=*` — for example `pillar`, `underground`, `wall` or `pipe`.
- `fire_hydrant:position=*` — the hydrant's position relative to the road or property.
- `water_source=*` — where the water comes from, when known.
- `fire_hydrant:pressure=*`, `fire_hydrant:diameter=*` and `fire_hydrant:flow_capacity=*` — only when known.
- `ref=*` — a reference identifier visible on the hydrant or its signage.

Map the point at the physical hydrant cover or outlet, not at the nearby marker plate. Do not confuse a hydrant with an `emergency=fire_service_inlet`, which is an inlet used to pump water into a building.

On a standard metric UK yellow H plate, the upper figure gives the water-main diameter in millimetres and the lower figure gives the distance to the hydrant in metres. Older plates may use inches and feet. In OSM, a bare numeric `fire_hydrant:diameter` value is millimetres; make imperial values explicit (for example, `4"`). Do not guess a unit or technical detail. Use the plate's distance and direction to locate the physical cover, but place the OSM point on the cover or outlet itself.

Follow local mapping guidance and do not enter private, speculative or safety-sensitive information. Any bulk import must follow the [OSM import guidelines](https://wiki.openstreetmap.org/wiki/Import/Guidelines) and be discussed with the local community first.

## Data collection

The scheduled workflow refreshes one UK ITL1 region each hour between 05:17 and 16:17 UTC. The scheduler chooses the region with the oldest recorded attempt. Collection is sequential and uses fallback Overpass providers; no parallel requests are made.

Local-authority collections are manual and opt-in. They are not part of the hourly schedule, so they do not generate hundreds of additional Overpass requests automatically.

From **Actions → Test and publish dashboard → Run workflow**, maintainers can choose one of these scopes:

- Leave **region** as `auto` to collect the least recently attempted region, or select one region.
- Select **all_regions** to refresh all 12 UK regions sequentially.
- Set **subregions_region** to refresh every local-authority area within one UK region (for example, `scotland`).
- Enter a **subregion** slug to refresh one area (for example, `north-ayrshire`).
- Select **all_subregions** only when a full 361-area collection is intended.

The equivalent local commands are:

```bash
python scripts/collect_data.py
python scripts/collect_data.py --region scotland
python scripts/collect_data.py --all-regions
python scripts/collect_data.py --subregion north-ayrshire
python scripts/collect_data.py --subregions-for-region scotland
python scripts/collect_data.py --all-subregions
```

Batches run sequentially and continue after individual area failures. Successful snapshots and failure status are saved and published; the workflow reports a failed collection after deployment so incomplete scopes can be retried. A failed refresh retains the last successful snapshot.

## Dashboard contributions

- Keep the site static and suitable for GitHub Pages.
- Keep the collector on a low request cadence and respect Overpass instance usage policies.
- Do not add synthetic figures to the live data files.
- Do not commit private reference-source exports, conflation files or candidate records.
- Add tests for data-normalisation or aggregation changes.
