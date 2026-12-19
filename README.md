# Fire Hydrant Editathon Dashboard

A static dashboard tracking OpenStreetMap fire hydrant mapping across the 12 UK International Territorial Level 1 (ITL1) regions. It provides a UK overview and independent regional maps, registers, counts, tag completeness and histories.

Live site: https://moohan.github.io/fire-hydrant-editathon/

## Data and measures

- Active: emergency=fire_hydrant.
- Legacy: amenity=fire_hydrant, kept separate.
- Disused: disused:emergency=fire_hydrant, kept separate.
- Tag completeness uses active objects as its denominator.
- Each region establishes its own baseline on its first successful collection. Later snapshots report additions and removals from that region's active OSM object set.
- Failed regional refreshes retain the previous snapshot and record the failed attempt in scheduler state.

This measures what is mapped in OSM, not an authoritative hydrant register. Mapper usernames, user IDs and changeset IDs are not retained.

## Collection and hosting

GitHub Actions runs hourly from 05:17 to 16:17 UTC. Each run refreshes one region, selected by oldest last-attempt time. This spreads collection across the day and lets the scheduler move on after a failure. Manual runs can select a region; leaving the input blank selects the least recently attempted region.

The collector downloads and caches official ONS January 2025 ITL1 boundaries, queries Overpass within the selected region's bounding tiles, then clips results against the actual region polygon. Requests are sequential; partial results from a provider are discarded before trying the next provider. Regional snapshots and histories are independent.

The site is static and hosted using GitHub Pages. Set Settings → Pages → Build and deployment → Source to GitHub Actions. The workflow requires contents: write, pages: write and id-token: write.

## Local development

    python -m http.server 8000 --directory site
    python scripts/collect_data.py --region yorkshire-and-the-humber
    python -m unittest discover -s tests -v

The collector uses only the Python standard library.

## Attribution

Regional boundaries: Office for National Statistics, International Territorial Level 1, January 2025, © Crown copyright and database right, Open Government Licence v3.0. OpenStreetMap data © OpenStreetMap contributors, available under the ODbL. Map tiles © OpenStreetMap contributors.

Mapping guidance: https://wiki.openstreetmap.org/wiki/Tag:emergency%3Dfire_hydrant

Repository: https://github.com/Moohan/fire-hydrant-editathon (MIT licensed code).
