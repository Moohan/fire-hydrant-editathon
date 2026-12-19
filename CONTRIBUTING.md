# Contributing

This project measures what is present in OpenStreetMap; it does not define local fire-service standards. Add only information that can be observed or sourced reliably. Do not guess technical specifications.

## Mapping basics

Use `emergency=fire_hydrant` for a fire hydrant. The OpenStreetMap Wiki describes useful additional tags including:

- `fire_hydrant:type=*` — for example `pillar`, `underground`, `wall`, or `pipe`.
- `fire_hydrant:position=*` — the hydrant's position relative to the road or property.
- `water_source=*` — where the water comes from, when known.
- `fire_hydrant:pressure=*`, `fire_hydrant:diameter=*`, and `fire_hydrant:flow_capacity=*` — only when known.
- `ref=*` — a reference identifier visible on the hydrant or its signage.

Map each hydrant as its own node where possible. Be careful not to confuse a hydrant with an `emergency=fire_service_inlet`, which is an inlet used to pump water into a building rather than a water source.

See the [OpenStreetMap fire hydrant tagging guide](https://wiki.openstreetmap.org/wiki/Tag:emergency%3Dfire_hydrant) before editing. Local conventions may differ, so follow local mapping guidance and do not enter private, speculative, or safety-sensitive information.

## Dashboard contributions

- Keep the site static and suitable for GitHub Pages.
- Keep the collector on a low request cadence and respect the Overpass instance's usage policy.
- Do not add synthetic figures to the live data files.
- Add tests for data-normalisation or aggregation changes.
