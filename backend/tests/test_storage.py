import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.studies import clear_sandbox
from app.storage import Store


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.store = Store(root / "data", root / "runtime")
        patcher = patch("app.studies.store", self.store)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.records = {
            ("clips", "clip-1"): {
                "id": "clip-1", "file": "audio/files/clip.wav", "sha256": "abc",
                "duration": 3,
            },
            ("packs", "pack-1"): {
                "id": "pack-1",
                "items": [{"clip_id": "clip-1", "reference_id": "ref-1"}],
            },
            ("experiments", "experiment-1"): {
                "id": "experiment-1", "pack_id": "pack-1",
                "created_at": "2026-10-26", "csv_next_P": 9, "csv_next_D": 4,
            },
        }

    def session(self, name, sandbox, **fields):
        session = {
            "id": name, "experiment_id": "experiment-1", "created_at": name,
            "sandbox": sandbox, "order": ["clip-1"], **fields,
        }
        self.records[("sessions", name)] = session
        return session

    def test_rater_ids_follow_saved_counters_and_existing_ids(self):
        self.session("a", False, csv_rater_id="P12")
        real = self.session("b", False)
        demo = self.session("c", True)
        another = self.session("d", False)
        rating = {"id": "rating-1", "session_id": "b"}
        self.records[("participants", "rating-1")] = rating
        self.store.assign_raters(self.records)
        self.assertEqual(
            [real["csv_rater_id"], demo["csv_rater_id"], another["csv_rater_id"]],
            ["P13", "D04", "P14"],
        )
        self.assertEqual(rating["csv_rater_id"], "P13")
        assigned = copy.deepcopy(self.records)
        self.store.assign_raters(self.records)
        self.assertEqual(self.records, assigned)

    def test_rater_counters_are_shared_across_experiments(self):
        self.records[("experiments", "experiment-2")] = {
            "id": "experiment-2", "csv_next_P": 20, "csv_next_D": 8,
        }
        first = self.session("a", False)
        second = self.session("b", False, experiment_id="experiment-2")
        demo = self.session("c", True)
        self.store.assign_raters(self.records)
        self.assertEqual(
            [first["csv_rater_id"], second["csv_rater_id"], demo["csv_rater_id"]],
            ["P20", "P21", "D08"],
        )

    def test_duplicate_rater_ids_are_rejected(self):
        self.session("a", False, csv_rater_id="P01")
        self.session("b", False, csv_rater_id="P01")
        with self.assertRaisesRegex(ValueError, "must be unique"):
            self.store.assign_raters(self.records)

    def test_clear_sandbox_retains_real_records_and_does_not_reuse_ids(self):
        self.session("a", False)
        self.session("b", True)
        for name, sandbox in [("a", False), ("b", True)]:
            self.records[("participants", name)] = {
                "id": name, "session_id": name, "clip_id": "clip-1",
                "sandbox": sandbox,
                "normalized": {"valence": 0.2, "arousal": 0.4, "dominance": 0.6},
            }
        self.store.persist(self.records)
        expected = {
            key: record for key, record in self.store.records().items()
            if key[0] not in ("sessions", "participants") or not record.get("sandbox")
        }
        with patch.object(self.store, "persist", wraps=self.store.persist) as persist:
            clear_sandbox()
            persist.assert_called_once()
        self.assertEqual(self.store.records(), expected)
        clear_sandbox()
        self.assertEqual(self.store.records(), expected)
        new_session = self.session("c", True)
        self.store.save("sessions", new_session)
        self.assertEqual(new_session["csv_rater_id"], "D05")


if __name__ == "__main__":
    unittest.main()
