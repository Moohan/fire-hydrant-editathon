# UK Fire Hydrant Editathon

A community project to improve fire-hydrant mapping in [OpenStreetMap](https://www.openstreetmap.org/). The dashboard helps mappers review existing data, find useful details to add and track mapping progress across the UK.

**[Open the live dashboard](https://moohan.github.io/fire-hydrant-editathon/)**

## Use the dashboard

- **Explore**: choose a UK region or a local-authority area, inspect the map, then search or filter the hydrant register. Each record links to its OpenStreetMap object.
- **Progress**: see mapped counts, tagging completeness and collection history.
- **Sort nearest to me**: optionally use your browser location to prioritise nearby mapped hydrants. Your location is processed in the browser and is not saved.

The dashboard describes what is currently mapped in OpenStreetMap. It cannot show how many hydrants are missing or calculate real-world coverage without a separate, complete and current inventory.

## Help improve the map

The most useful contribution is to add hydrants that are not yet mapped. Local knowledge and field surveys are important; independent council or water-provider records can also provide leads where their accuracy and licence permit reuse.

When mapping a hydrant:

- Place the OSM point on the physical hydrant cover or outlet, not on its nearby yellow sign.
- Add the type and position where they can be observed.
- On a UK yellow H plate, the upper figure normally gives the water-main diameter and the lower figure gives the distance to the hydrant. Record units correctly: a bare OSM diameter value is in millimetres; make imperial values explicit.
- Do not guess missing details or treat an unmatched reference point as a confirmed missing hydrant.

See the [OpenStreetMap fire-hydrant tagging guide](https://wiki.openstreetmap.org/wiki/Tag:emergency%3Dfire_hydrant) and [contribution guidance](CONTRIBUTING.md) before editing. Bulk imports must follow the [OSM import guidelines](https://wiki.openstreetmap.org/wiki/Import/Guidelines) and be discussed with the local OSM community.

## Data and attribution

The dashboard uses OpenStreetMap data and displays its attribution. OSM data is available under the [Open Database Licence](https://www.openstreetmap.org/copyright).

Mapped counts and tag-completeness measures describe OSM records only. A coordinate being present does not prove that a hydrant has been positioned accurately. External datasets have their own coverage, provenance and licensing conditions; use them as leads, not automatic additions.

## Run locally

The dashboard is a static site. The collector and tests use the Python standard library; the dashboard tests also require Node.js.

```bash
python -m http.server 8000 --directory site
```

Open http://localhost:8000. To collect data or run the test suite:

```bash
python scripts/collect_data.py --region scotland
python scripts/collect_data.py --subregions-for-region scotland
python -m unittest discover -s tests -v
node --check site/assets/dashboard.js
node --test tests/test_dashboard.js
```

Collection and deployment details, geographic sources, safeguards and reference-data handling are documented in [Maintaining the dashboard](docs/MAINTAINING.md).

## Licence

The project code and documentation are available under the MIT Licence. OpenStreetMap data and other third-party sources remain subject to their own terms.
