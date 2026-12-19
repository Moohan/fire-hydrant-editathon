# Fire Hydrant Editathon Dashboard

A static dashboard for tracking OpenStreetMap fire hydrant mapping across the United Kingdom. It shows the mapped-object count, daily change, tag completeness, hydrant types, a map and an inspectable register.

## Live site

Once GitHub Pages has completed its first deployment: https://moohan.github.io/fire-hydrant-editathon/

## Data and measures

- Active count: `emergency=fire_hydrant`.
- Legacy count: `amenity=fire_hydrant`, kept separate.
- Disused count: `disused:emergency=fire_hydrant`, kept separate.
- Tag completeness: the share of active objects with a value for each tracked attribute.
- History: the first successful collection establishes the baseline. Later daily snapshots report additions and removals from the active OSM object set.

This is a measure of what is mapped in OSM, not an authoritative register of hydrants on the ground. Missing OSM objects do not prove that no hydrant exists. OSM contributors retain copyright in their data; data is available under the ODbL. Map tiles and data attribution are shown on the dashboard.

## Hosting and refresh

The site is static and hosted using GitHub Pages. GitHub Actions runs the collector daily at 05:17 UTC and deploys the site. No database, server or API key is required.

1. In **Settings → Pages**, set **Build and deployment → Source** to **GitHub Actions**.
2. Open **Actions → Refresh data and deploy dashboard** and run the workflow manually.
3. The first successful collection establishes the baseline; subsequent runs add history.
4. The workflow also runs daily.

The workflow requires repository permissions `contents: write`, `pages: write` and `id-token: write`, already declared in `.github/workflows/deploy.yml`.

## Scope

The default area is the United Kingdom. Edit `config.json` to change the Overpass area selector and label. The collector uses public Overpass instances, requests a single bounded-area snapshot per run and stores only a limited allow-list of useful tags. Mapper usernames, user IDs and changeset IDs are not retained.

## Local development

```bash
python -m http.server 8000 --directory site
python scripts/collect_data.py
python -m unittest discover -s tests -v
```

Then open http://localhost:8000. The collector uses only the Python standard library.

## Mapping guidance

Use [`emergency=fire_hydrant`](https://wiki.openstreetmap.org/wiki/Tag:emergency%3Dfire_hydrant) and add details only when they can be observed or reliably sourced. See [CONTRIBUTING.md](CONTRIBUTING.md) before editing.

## Repository

[Moohan/fire-hydrant-editathon](https://github.com/Moohan/fire-hydrant-editathon) · MIT licensed code.
