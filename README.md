# Fire Hydrant Editathon

A community project to improve fire-hydrant mapping in [OpenStreetMap](https://www.openstreetmap.org/). The dashboard helps contributors explore mapped hydrants, review useful details and identify areas where local surveying could improve the map.

**[Open the live dashboard](https://moohan.github.io/fire-hydrant-editathon/)**

## Use the dashboard

- **Explore** maps and review lists for UK regions and local-authority areas with collected data.
- **Progress** summarises mapped objects, tagging completeness and collection history.
- In a regional register, optionally sort mapped hydrants by distance from your current location. Location is processed in the browser and is not sent to the project.
- The register links directly to each OpenStreetMap object so contributors can inspect and improve it.

## Contribute

The most useful contribution is adding a hydrant that is not yet mapped, or improving the location and details of one that is.

Map the point at the physical hydrant cover or outlet, not at its nearby yellow marker plate. Add details only when they can be observed or reliably sourced. On a UK yellow plate, the upper figure usually describes the water-main diameter and the lower figure the distance to the hydrant; use the [OpenStreetMap fire-hydrant tagging guide](https://wiki.openstreetmap.org/wiki/Tag:emergency%3Dfire_hydrant) for mapping conventions.

The dashboard can only show objects already present in OpenStreetMap. An unmatched external record or a review prompt is a lead to check, not proof that a hydrant is missing or incorrectly mapped. Do not guess technical details or carry out bulk imports without following the [OpenStreetMap import guidelines](https://wiki.openstreetmap.org/wiki/Import/Guidelines) and consulting the local community.

## Understand the data

Counts and completeness figures describe the hydrants currently mapped in OpenStreetMap. They are not an authoritative asset register, a measure of real-world coverage or an estimate of how many hydrants are missing. Regional snapshots are collected at different times. Local-authority snapshots are refreshed manually and an area is available in Explore only after its first successful collection.

The project uses OpenStreetMap data and displays the required attribution. Mapper usernames, user IDs and changeset IDs are not retained in the published snapshots. Potential third-party reference data is not published or used to prefill OSM edits unless its provenance, licence and reuse terms have been checked.

## Run and test locally

Requirements: Python 3.10 or later. Node.js is needed to run the dashboard interaction tests.

```bash
python -m http.server 8000 --directory site
```

Open [http://localhost:8000](http://localhost:8000).

Run the tests and checks:

```bash
python -m unittest discover -s tests -v
node --check site/assets/dashboard.js
node --test tests/test_dashboard.js
```

The data collector uses the Python standard library. Maintainer collection commands and workflow options are documented in [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence and attribution

The project code and documentation are MIT licensed; see [LICENSE](LICENSE). OpenStreetMap data is available under the [Open Database Licence (ODbL)](https://www.openstreetmap.org/copyright). These licences apply separately.
