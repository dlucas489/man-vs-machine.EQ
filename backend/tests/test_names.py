import copy
import csv
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import analysis, catalog, main
from app.storage import Store


class AudioNameTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.store = Store(root / "data", root / "runtime")
        for module in (catalog, analysis, main):
            patcher = patch.object(module, "store", self.store)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        item = {"clip_id": "clip-1", "reference_id": "ref-1", "source_id": "original-source"}
        records = {
            ("clips", "clip-1"): {
                "id": "clip-1", "file": "audio/files/clip.wav", "sha256": "abc",
                "duration": 3,
            },
            ("reference", "ref-1"): {
                "id": "ref-1", "clip_id": "clip-1", "source_id": "original-source",
                "normalized": {"valence": 1 / 3, "arousal": 2 / 3, "dominance": 1 / 6},
            },
            ("packs", "pack-1"): {"id": "pack-1", "items": [copy.deepcopy(item)]},
            ("packs", "pack-2"): {"id": "pack-2", "items": [copy.deepcopy(item)]},
            ("experiments", "experiment-1"): {
                "id": "experiment-1", "pack_id": "pack-1", "created_at": "2026-10-26",
                "comparison_items": [{**item, "prediction_ids": {}}],
            },
        }
        self.store.persist(records)

    def test_rename_survives_rebuild_without_changing_source_data(self):
        expected = copy.deepcopy(self.store.records())
        response = self.client.patch("/api/audio/clip-1", json={"name": "  LibriSpeech DEMO 1  "})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["name"], "LibriSpeech DEMO 1")
        expected[("clips", "clip-1")]["name"] = "LibriSpeech DEMO 1"
        self.store.rebuild()
        self.assertEqual(self.store.records(), expected)
        with self.store.master.open(newline="", encoding="utf-8") as source:
            row = next(csv.DictReader(source))
        self.assertEqual(row["audio_name"], "LibriSpeech DEMO 1")
        self.assertEqual(float(row["GtruthV"]), 1 / 3)

    def test_repeated_renames_update_shared_pack_and_frozen_experiment_views(self):
        for name in ("First name", "New name, with punctuation"):
            catalog.rename_audio("clip-1", name)
            for pack_id in ("pack-1", "pack-2"):
                clip = catalog.pack_detail(pack_id)["clips"][0]
                self.assertEqual(clip["name"], name)
                self.assertEqual(clip["source_id"], "original-source")
            clip = analysis.comparison("experiment-1")["pack"]["clips"][0]
            self.assertEqual(clip["name"], name)

    def test_invalid_or_missing_clip_does_not_modify_storage(self):
        before = self.store.records()
        for name in ("", "   ", "x" * 201, None):
            response = self.client.patch("/api/audio/clip-1", json={"name": name})
            self.assertEqual(response.status_code, 422)
        response = self.client.patch("/api/audio/missing", json={"name": "Valid name"})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.store.records(), before)


if __name__ == "__main__":
    unittest.main()
