import copy
import csv
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import analysis, catalog, inference, main, studies
from app.schemas import ExperimentInput, SessionInput
from app.storage import Store


class NameTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.store = Store(root / "data", root / "runtime")
        for module in (catalog, analysis, inference, main, studies):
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
                **ExperimentInput(name="Original experiment", pack_id="pack-1").model_dump(),
                "id": "experiment-1", "pack_id": "pack-1", "created_at": "2026-10-26",
                "status": "open", "closed_at": None,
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

    def test_pack_rename_updates_catalog_details_and_frozen_analysis(self):
        expected = copy.deepcopy(self.store.records())
        for name in ("A" * 200, 'New pack, “α”'):
            response = self.client.patch("/api/packs/pack-1", json={"name": f"  {name}  "})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["name"], name)
            expected[("packs", "pack-1")]["name"] = name
            self.store.rebuild()
            self.assertEqual(self.store.records(), expected)
            self.assertEqual(self.client.get("/api/packs/pack-1").json()["name"], name)
            result = self.client.get("/api/analysis/experiment-1").json()
            self.assertEqual(result["pack"]["name"], name)
            with patch.object(inference, "model_status", return_value={}):
                packs = self.client.get("/api/catalog").json()["packs"]
            self.assertEqual(next(pack for pack in packs if pack["id"] == "pack-1")["name"], name)

    def test_experiment_rename_updates_active_session_and_closed_analysis(self):
        session = studies.create_session(SessionInput(
            experiment_id="experiment-1", participant="Participant"))
        expected = copy.deepcopy(self.store.records())
        response = self.client.patch("/api/experiments/experiment-1", json={"name": "  New experiment  "})
        self.assertEqual(response.status_code, 200)
        expected[("experiments", "experiment-1")]["name"] = "New experiment"
        self.store.rebuild()
        self.assertEqual(self.store.records(), expected)
        current_session = self.client.get(f"/api/sessions/{session['id']}").json()
        self.assertEqual(current_session["experiment"]["name"], "New experiment")
        studies.discard_session(session["id"])
        studies.close_experiment("experiment-1")
        expected = copy.deepcopy(self.store.records())
        name = "Closed experiment, renamed"
        response = self.client.patch("/api/experiments/experiment-1", json={"name": name})
        self.assertEqual(response.status_code, 200)
        expected[("experiments", "experiment-1")]["name"] = name
        self.store.rebuild()
        self.assertEqual(self.store.records(), expected)
        result = self.client.get("/api/analysis/experiment-1").json()
        self.assertEqual(result["experiment"]["name"], name)
        self.assertEqual(result["experiment"]["status"], "closed")
        with patch.object(inference, "model_status", return_value={}):
            experiments = self.client.get("/api/catalog").json()["experiments"]
        self.assertEqual(experiments[0]["name"], name)

    def test_invalid_or_missing_records_do_not_modify_storage(self):
        before = self.store.records()
        for category, identifier in (("audio", "clip-1"), ("packs", "pack-1"),
                                     ("experiments", "experiment-1")):
            for name in ("", "   ", "x" * 201, None, 123):
                with self.subTest(category=category, name=name):
                    response = self.client.patch(f"/api/{category}/{identifier}", json={"name": name})
                    self.assertEqual(response.status_code, 422)
            response = self.client.patch(f"/api/{category}/missing", json={"name": "Valid name"})
            self.assertEqual(response.status_code, 404)
            response = self.client.patch(f"/api/{category}/{identifier}",
                                         json={"name": "Valid name", "status": "closed"})
            self.assertEqual(response.status_code, 422)
        self.assertEqual(self.store.records(), before)


if __name__ == "__main__":
    unittest.main()
