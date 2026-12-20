import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "compare_reference.py"
spec = importlib.util.spec_from_file_location("compare_reference", SCRIPT)
compare_reference = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare_reference)


class ReferenceComparisonTests(unittest.TestCase):
    def write_json(self, folder, name, payload):
        path = Path(folder) / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_geojson_points_are_read_with_stable_source_ids(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_json(folder, "reference.geojson", {
                "type": "FeatureCollection",
                "features": [{
                    "type": "Feature",
                    "properties": {"UUID": "council-123"},
                    "geometry": {"type": "Point", "coordinates": [-4.7, 55.6]},
                }],
            })
            points = compare_reference.load_reference_points(path)
        self.assertEqual(points, [{"id": "council-123", "lat": 55.6, "lon": -4.7}])

    def test_projected_geojson_is_rejected_until_reprojected_to_wgs84(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_json(folder, "projected.geojson", {
                "type": "FeatureCollection",
                "crs": {"type": "name", "properties": {"name": "EPSG:27700"}},
                "features": [],
            })
            with self.assertRaisesRegex(ValueError, "not WGS84"):
                compare_reference.load_reference_points(path)

    def test_non_point_features_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_json(folder, "invalid.geojson", {
                "type": "FeatureCollection",
                "features": [{
                    "type": "Feature",
                    "properties": {},
                    "geometry": {"type": "LineString", "coordinates": [[-4.7, 55.6], [-4.8, 55.7]]},
                }],
            })
            with self.assertRaisesRegex(ValueError, "not a GeoJSON Point"):
                compare_reference.load_reference_points(path)

    def test_one_to_one_assignment_maximises_matches_before_minimising_distance(self):
        metres_per_degree = 111_195.0
        references = [
            {"id": "r1", "lat": 0.0, "lon": 0.0},
            {"id": "r2", "lat": 0.0, "lon": 25 / metres_per_degree},
        ]
        hydrants = [
            {"type": "node", "id": 1, "lat": 0.0, "lon": 10 / metres_per_degree},
            {"type": "node", "id": 2, "lat": 0.0, "lon": -29 / metres_per_degree},
        ]
        matches = compare_reference.minimum_cost_matching(references, hydrants)
        self.assertEqual(set(matches), {0, 1})
        self.assertEqual(matches[0][0], 1)
        self.assertEqual(matches[1][0], 0)

    def test_review_bands_and_sign_nearby_warning_are_separate_from_additions(self):
        reference = [{"id": "ref-1", "lat": 55.6, "lon": -4.7}]
        hydrants = [{"type": "node", "id": 123, "lat": 55.6, "lon": -4.7}]
        signs = [{"type": "node", "id": 456, "lat": 55.60005, "lon": -4.7}]
        result = compare_reference.compare(reference, hydrants, signs)
        record = result["records"][0]
        self.assertEqual(record["classification"], "probable_match")
        self.assertEqual(record["nearest_sign_object"], "node/456")
        self.assertIn("physical cover", record["review_note"])
        self.assertFalse(result["osm_prefill_enabled"])
        self.assertIsNone(result["summary"]["coverage_percentage"])

    def test_unmatched_reference_is_a_candidate_not_a_confirmed_missing_hydrant(self):
        reference = [{"id": "ref-1", "lat": 55.6, "lon": -4.7}]
        hydrants = [{"type": "node", "id": 123, "lat": 55.61, "lon": -4.7}]
        result = compare_reference.compare(reference, hydrants, [])
        self.assertEqual(result["records"][0]["classification"], "candidate_omission")
        self.assertIn("field verification", result["records"][0]["review_note"].lower())

    def test_output_cannot_be_written_to_an_unignored_repository_path(self):
        with self.assertRaisesRegex(ValueError, "git-ignored private-data"):
            compare_reference.validate_private_output(compare_reference.ROOT / "comparison.json")
        with self.assertRaisesRegex(ValueError, "public site directory"):
            compare_reference.validate_private_output(compare_reference.PUBLIC_SITE / "data" / "comparison.json")

    def test_private_output_cannot_escape_into_public_site_through_symlinks(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "repo"
            site = root / "site"
            site.mkdir(parents=True)
            private = root / "private-data"
            private.symlink_to(site, target_is_directory=True)
            with (
                patch.object(compare_reference, "ROOT", root),
                patch.object(compare_reference, "REPOSITORY_ROOT", root),
                patch.object(compare_reference, "PUBLIC_SITE", site),
                patch.object(compare_reference, "PRIVATE_DATA", private),
            ):
                with self.assertRaisesRegex(ValueError, "public site directory"):
                    compare_reference.validate_private_output(private / "comparison.json")

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "repo"
            site = root / "site"
            private = root / "private-data"
            site.mkdir(parents=True)
            private.mkdir()
            (site / "private-link").symlink_to(private, target_is_directory=True)
            with patch.object(compare_reference, "ROOT", root), \
                 patch.object(compare_reference, "REPOSITORY_ROOT", root), \
                 patch.object(compare_reference, "PUBLIC_SITE", site), \
                 patch.object(compare_reference, "PRIVATE_DATA", private):
                with self.assertRaisesRegex(ValueError, "public site directory"):
                    compare_reference.validate_private_output(site / "private-link" / "comparison.json")


    def test_output_resolution_preserves_symlink_and_parent_component_semantics(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "repo"
            site = root / "site"
            private = root / "private-data"
            actual = private / "actual" / "nested"
            site.mkdir(parents=True)
            actual.mkdir(parents=True)
            (private / "alias").symlink_to(actual, target_is_directory=True)
            requested = private / "alias" / ".." / "comparison.json"
            with (
                patch.object(compare_reference, "ROOT", root),
                patch.object(compare_reference, "REPOSITORY_ROOT", root),
                patch.object(compare_reference, "PUBLIC_SITE", site),
                patch.object(compare_reference, "PRIVATE_DATA", private),
            ):
                output = compare_reference.validate_private_output(requested)
            self.assertEqual(output, actual.parent / "comparison.json")

    def test_output_is_allowed_inside_git_ignored_private_data(self):
        output = compare_reference.validate_private_output(
            compare_reference.PRIVATE_DATA / "north-ayrshire" / "comparison.json"
        )
        self.assertEqual(output, compare_reference.PRIVATE_DATA / "north-ayrshire" / "comparison.json")


if __name__ == "__main__":
    unittest.main()
