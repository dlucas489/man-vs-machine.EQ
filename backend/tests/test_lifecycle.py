import copy
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from fastapi.testclient import TestClient

from app import analysis, catalog, inference, main, onboarding, storage, studies, worker
from app.schemas import ExperimentInput, RatingInput, RunInput, SessionInput
from app.storage import Store


class StudyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.store = Store(root / "data", root / "runtime")
        for module in (studies, analysis, catalog, inference, main, worker):
            patcher = patch.object(module, "store", self.store)
            patcher.start()
            self.addCleanup(patcher.stop)
        records = {}
        for index in (1, 2):
            clip_id = f"clip-{index}"
            path = self.store.data / f"audio/files/{index}.wav"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f"audio-{index}".encode())
            records[("clips", clip_id)] = {
                "id": clip_id, "file": f"audio/files/{index}.wav", "duration": 3,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
            records[("reference", f"ref-{index}")] = {
                "id": f"ref-{index}", "clip_id": clip_id,
                "raw": dict.fromkeys(studies.DIMENSIONS, 4),
                "normalized": dict.fromkeys(studies.DIMENSIONS, 0.5),
                "scale": {"minimum": 1, "maximum": 7, "step": 1},
                "created_at": "2026-01-01", "source_id": f"Audio {index}",
            }
            for model in inference.MODELS:
                prediction = self.prediction(clip_id, model)
                records[("predictions", prediction["id"])] = prediction
        records[("packs", "pack-1")] = {
            "id": "pack-1", "name": "Test pack", "created_at": "2026-01-01",
            "items": [{"clip_id": f"clip-{i}", "reference_id": f"ref-{i}",
                       "source_id": f"Audio {i}"} for i in (1, 2)],
        }
        self.store.persist(records)

    def prediction(self, clip_id, model, suffix="old", score=0.4):
        return {
            "id": f"prediction-{clip_id}-{model}-{suffix}", "clip_id": clip_id,
            "model": model, "fingerprint": model + suffix,
            "configuration": {"model": model, "revision": suffix},
            "raw": dict.fromkeys(studies.DIMENSIONS, score),
            "normalized": dict.fromkeys(studies.DIMENSIONS, score),
            "created_at": "2026-01-01" if suffix == "old" else "2026-02-01",
        }

    def open(self, **fields):
        return studies.create_experiment(ExperimentInput(
            name="Test Run", pack_id="pack-1", order="fixed", **fields))

    def start(self, experiment):
        return studies.create_session(SessionInput(
            experiment_id=experiment["id"], participant="Participant"))

    def answer(self, session, position):
        with patch.object(studies, "timestamp", return_value="2000-01-01T00:00:00+00:00"):
            studies.start_playback(session["id"], position)
        studies.finish_playback(session["id"], position)
        return studies.submit_rating(session["id"], RatingInput(
            position=position, values=dict.fromkeys(studies.DIMENSIONS, 4)))

    def complete(self, session):
        for position in range(session["total"]):
            session = self.answer(session, position)
        return session

    def onboarding_packs(self):
        records = self.store.records()
        items = []
        for index in range(10):
            clip_id = f"check-{index}"
            records[("clips", clip_id)] = {
                **records[("clips", "clip-1")], "id": clip_id,
            }
            items.append({"clip_id": clip_id, "contains_beep": index < 5})
        speech = records[("packs", "pack-1")]["items"]
        third = {**speech[0], "clip_id": "clip-3", "reference_id": "ref-3"}
        (self.store.data / "audio/files/3.wav").write_bytes(b"audio-3")
        records[("clips", "clip-3")] = {
            **records[("clips", "clip-1")], "id": "clip-3", "file": "audio/files/3.wav",
            "sha256": hashlib.sha256(b"audio-3").hexdigest(),
        }
        records[("reference", "ref-3")] = {
            **records[("reference", "ref-1")], "id": "ref-3", "clip_id": "clip-3",
        }
        for pack_id, members in {
            "sound": items,
            "speech": [items[0], items[-1], speech[0]],
            "calibration": [*speech, third],
        }.items():
            records[("packs", pack_id)] = {
                "id": pack_id, "name": pack_id, "items": members, "non_speech": True,
                "created_at": "2026-11-18",
            }
        self.store.persist(records)
        return {
            "sound_check": "sound", "speech_check": "speech",
            "valence_1d": "pack-1", "arousal_1d": "pack-1", "dominance_1d": "pack-1",
            "examples": "pack-1", "calibration_3d": "calibration",
        }

    def start_sound_check_session(self):
        return self.start(self.open(onboarding_packs=self.onboarding_packs()))

    def test_open_freezes_enriched_roles_and_allows_shared_recordings(self):
        selections = self.onboarding_packs()
        with self.assertRaisesRegex(ValueError, "listening-check answer key"):
            self.open(onboarding_packs={**selections, "sound_check": "pack-1"})
        experiment = self.open(onboarding_packs=selections)
        saved = self.store.get("experiments", experiment["id"])
        self.assertEqual(saved["scale"], {"minimum": 1, "maximum": 5, "step": 0.5})
        self.assertEqual(saved["input_order"], "random")
        self.assertEqual(saved["onboarding_packs"], selections)
        items = saved["onboarding_items"]
        self.assertEqual([i["purpose"] for i in items["valence_1d"]], ["demo", "practice"])
        self.assertEqual([i["audio_type"] for i in items["speech_check"]], ["tone", "silence", "speech"])
        self.assertEqual(len(items["calibration_3d"]), 3)
        with self.assertRaisesRegex(ValueError, "experiments using this Audio Pack"):
            catalog.delete_pack("sound")
        # A later pack edit must not change the clips in this experiment.
        collection = self.store.get("packs", "pack-1")
        collection["items"].pop(0)
        self.store.save("packs", collection)
        session = self.start(experiment)
        self.assertEqual(self.store.get("sessions", session["id"])["order"], ["clip-1", "clip-2"])

    def test_sound_check_gates_collection_and_replaces_only_missed_trials(self):
        with TestClient(main.app) as client:
            session = self.start_sound_check_session()
            url = f"/api/sessions/{session['id']}"
            state = session["onboarding"]
            self.assertIsNone(session["clip"])
            self.assertEqual(state["stage"], "welcome")
            self.assertEqual(client.get(state["preview_url"]).content[:4], b"RIFF")

            def action(kind, **extra):
                payload = {"action": kind, "version": state["version"], **extra}
                response = client.post(f"{url}/onboarding", json=payload)
                self.assertEqual(response.status_code, 200, response.text)
                return response.json()["onboarding"]

            state = action("begin")
            first_uri = state["trial"]["audio_url"]
            self.assertEqual(client.get(first_uri).content, b"audio-1")
            self.assertEqual(client.post(f"{url}/onboarding", json={
                "action": "answer", "version": state["version"], "contains_beep": False,
            }).status_code, 400)
            successes = []
            heard = []
            for attempt in range(6):
                saved = self.store.get("sessions", session["id"])["onboarding"]
                clip_id = saved["trial"]["clip_id"]
                self.assertNotIn(clip_id, heard)
                heard.append(clip_id)
                tone = int(clip_id.split("-")[1]) < 5
                self.assertNotIn(clip_id, state["trial"]["audio_url"])
                with patch.object(onboarding, "timestamp", return_value="2000-01-01T00:00:00+00:00"):
                    state = action("play")
                state = action("ended")
                if attempt:
                    successes.append(tone)
                else:
                    first_type = tone
                if attempt == 1:
                    self.assertEqual(tone, first_type)
                previous = state["version"]
                choice = tone if attempt else not tone
                state = action("answer", contains_beep=choice)
                repeated = client.post(f"{url}/onboarding", json={
                    "action": "answer", "version": previous, "contains_beep": choice,
                })
                self.assertEqual(repeated.json()["onboarding"], state)
                self.assertEqual(state["correct"], attempt)
                self.assertEqual(state["last_correct"], bool(attempt))
            self.assertEqual(state["stage"], "speech_check")
            self.assertIn(sum(successes), (2, 3))
            self.assertEqual(client.get(first_uri).status_code, 404)
            self.assertIsNone(client.get(url).json()["clip"])
            for route in ("play", "ended", "ratings"):
                payload = {"position": 0}
                if route == "ratings":
                    payload["values"] = dict.fromkeys(studies.DIMENSIONS, 3)
                self.assertEqual(client.post(f"{url}/{route}", json=payload).status_code, 400)
            self.assertEqual(self.store.list("participants"), [])

    def test_exhausted_sound_check_restarts_at_welcome_and_rejects_stale_actions(self):
        session = self.start_sound_check_session()
        state = session["onboarding"]

        def action(kind, **extra):
            return studies.update_onboarding(session["id"], onboarding.OnboardingAction(
                action=kind, version=state["version"], **extra,
            ))["onboarding"]

        state = action("begin")
        for _ in range(5):
            saved = self.store.get("sessions", session["id"])["onboarding"]
            expected = saved["targets"][-1] == "tone"
            with patch.object(onboarding, "timestamp", return_value="2000-01-01T00:00:00+00:00"):
                state = action("play")
            state = action("ended")
            state = action("answer", contains_beep=not expected)
        self.assertEqual(state["stage"], "sound_exhausted")
        self.assertNotIn("trial", state)
        state = action("restart")
        self.assertEqual((state["stage"], state["correct"]), ("welcome", 0))
        with self.assertRaisesRegex(ValueError, "no longer current"):
            studies.update_onboarding(session["id"], onboarding.OnboardingAction(action="begin", version=0))
        state = action("begin")
        self.assertEqual(state["stage"], "sound_check")
        studies.initialize()
        self.assertEqual(self.store.list("sessions"), [])

    def start_speech_check_session(self, *, only_shared_checks=False, selections=None):
        selections = selections or self.onboarding_packs()
        records = self.store.records()
        checks = records["packs", "sound"]["items"]
        # Exactly five sound trials makes the later cross-stage overlap deterministic.
        records["packs", "sound"]["items"] = [checks[i] for i in (0, 1, 2, 5, 6)]
        speech = records["packs", "pack-1"]["items"]
        members = [checks[0], checks[6], speech[0]]
        if not only_shared_checks:
            members.extend([checks[3], checks[4], checks[7], checks[8], speech[1]])
        records["packs", "speech"]["items"] = members
        records["clips", "clip-1"]["duration"] = 8
        self.store.persist(records)
        session = self.start(self.open(onboarding_packs=selections))
        state = self.onboarding_action(session["id"], session["onboarding"], "begin")
        for _ in range(5):
            clip_id = self.store.get("sessions", session["id"])["onboarding"]["trial"]["clip_id"]
            state = self.listen_to_check(session["id"], state)
            state = self.onboarding_action(session["id"], state, "answer",
                                           contains_beep=clip_id in {"check-0", "check-1", "check-2"})
        self.assertEqual(state["stage"], "speech_check")
        return session["id"], state

    def onboarding_action(self, session_id, state, kind, **values):
        action = onboarding.OnboardingAction(action=kind, version=state["version"], **values)
        return studies.update_onboarding(session_id, action)["onboarding"]

    def listen_to_check(self, session_id, state, **playback):
        with patch.object(onboarding, "timestamp", return_value="2000-01-01T00:00:00+00:00"):
            state = self.onboarding_action(session_id, state, "play", **playback)
        return self.onboarding_action(session_id, state, "ended", **playback)

    def test_speech_check_plays_unheard_replacements_and_requires_each_class(self):
        with TestClient(main.app) as client:
            session_id, state = self.start_speech_check_session()
            url = f"/api/sessions/{session_id}"
            state = self.onboarding_action(session_id, state, "begin")
            seen = set()
            passed = set()
            missed = None
            for attempt in range(4):
                self.assertEqual(state["stage"], "speech_trials")
                trial = state["trial"]
                self.assertEqual(trial["window_seconds"], 8)
                self.assertNotIn("audio_type", trial)
                self.assertNotIn("clip_id", trial)
                self.assertEqual(client.get(trial["audio_url"]).status_code, 200)
                clip_id = self.store.get("sessions", session_id)["onboarding"]["trial"]["clip_id"]
                self.assertNotIn(clip_id, seen | {"check-0", "check-6"})
                seen.add(clip_id)
                correct = {"check-3": "tone", "check-4": "tone", "check-7": "silence",
                           "check-8": "silence", "clip-1": "speech", "clip-2": "speech"}[clip_id]
                if attempt == 0:
                    for choice, status in [({"audio_type": correct}, 400), ({"audio_type": "music"}, 422),
                                           ({"audio_type": correct, "contains_beep": True}, 422)]:
                        self.assertEqual(client.post(url + "/onboarding", json={
                            "action": "answer", "version": state["version"], **choice,
                        }).status_code, status)
                if attempt == 2:
                    self.assertEqual(correct, missed)
                if correct == "tone":
                    with patch.object(onboarding, "timestamp", return_value="2000-01-01T00:00:00+00:00"):
                        state = self.onboarding_action(session_id, state, "play")
                    # The tone ended at 3 seconds, but the shared response window is 8.
                    with patch.object(onboarding, "datetime", wraps=datetime) as clock:
                        clock.now.return_value = datetime(2000, 1, 1, 0, 0, 4, tzinfo=timezone.utc)
                        with self.assertRaises(ValueError):
                            self.onboarding_action(session_id, state, "ended")
                    state = self.onboarding_action(session_id, state, "ended")
                else:
                    state = self.listen_to_check(session_id, state)
                if attempt == 1:
                    missed = correct
                    choice = "silence" if correct == "tone" else "tone"
                else:
                    choice = correct
                    self.assertNotIn(correct, passed)
                    passed.add(correct)
                version = state["version"]
                state = self.onboarding_action(session_id, state, "answer", audio_type=choice)
                self.assertEqual(state["correct"], len(passed))
                self.assertEqual(state["last_correct"], choice == correct)
                payload = {"action": "answer", "version": version, "audio_type": choice}
                self.assertEqual(client.post(url + "/onboarding", json=payload).json()["onboarding"], state)
                self.assertEqual(client.post(url + "/onboarding", json={
                    **payload, "audio_type": "speech" if choice != "speech" else "tone",
                }).status_code, 400)
                self.assertEqual(client.get(trial["audio_url"]).status_code, 404)
            self.assertEqual(passed, {"tone", "silence", "speech"})
            self.assertEqual(state["stage"], "equipment_confirmed")
            self.assertIsNone(client.get(url).json()["clip"])
            self.assertEqual(client.post(url + "/ratings", json={
                "position": 0, "values": dict.fromkeys(studies.DIMENSIONS, 3),
            }).status_code, 400)
            self.assertEqual(self.store.list("participants"), [])

    def test_exhausted_speech_check_restarts_from_passed_sound_with_full_pool(self):
        session_id, state = self.start_speech_check_session(only_shared_checks=True)
        state = self.onboarding_action(session_id, state, "begin")
        # The first attempt cannot cover all three classes with fresh clips.
        self.assertEqual(state["stage"], "speech_exhausted")
        self.assertNotIn("trial", state)
        version = state["version"]
        state = self.onboarding_action(session_id, state, "restart")
        self.assertEqual(state["stage"], "speech_check")
        self.assertGreater(state["version"], version)
        state = self.onboarding_action(session_id, state, "begin")
        answers = {"check-0": "tone", "check-6": "silence", "clip-1": "speech"}
        for _ in range(3):
            clip_id = self.store.get("sessions", session_id)["onboarding"]["trial"]["clip_id"]
            state = self.listen_to_check(session_id, state)
            state = self.onboarding_action(session_id, state, "answer", audio_type=answers.pop(clip_id))
        self.assertEqual(answers, {})
        self.assertEqual(state["stage"], "equipment_confirmed")

    def start_dimension_session(self, *, single_demo=False):
        selections = self.onboarding_packs()
        records = self.store.records()
        # A duplicate of the demo under a different ID must stay out of practice.
        records["clips", "demo-copy"] = {**records["clips", "clip-1"], "id": "demo-copy"}
        records["reference", "ref-copy"] = {
            **records["reference", "ref-1"], "id": "ref-copy", "clip_id": "demo-copy",
        }
        records["packs", "calibration"]["items"].append({
            "clip_id": "demo-copy", "reference_id": "ref-copy", "source_id": "Renamed demonstration",
        })
        # On a 1–7 reference scale 4.375 becomes 3.25 on 1–5, rounded half-up to 3.5.
        for ref_id in ("ref-2", "ref-3"):
            reference = records["reference", ref_id]
            reference["raw"] = {"valence": 4.375, "arousal": 1, "dominance": 7}
            reference["normalized"] = {"valence": 0.5625, "arousal": 0, "dominance": 1}
        # Low is deliberately first in the pack. The lesson presents high first.
        (self.store.data / "audio/files/low.wav").write_bytes(b"low")
        records["clips", "demo-low"] = {
            **records["clips", "clip-1"], "id": "demo-low", "file": "audio/files/low.wav",
            "sha256": hashlib.sha256(b"low").hexdigest(),
        }
        records["packs", "calibration"]["items"].insert(0, {
            "clip_id": "demo-low", "reference_id": "ref-low", "source_id": "Low example",
        })
        for clip_id, ref_id, level in (("demo-low", "ref-low", 0.125), ("clip-1", "ref-1", 0.875)):
            records["reference", ref_id] = {
                **records["reference", "ref-1"], "id": ref_id, "clip_id": clip_id,
                "normalized": dict.fromkeys(studies.DIMENSIONS, level),
                "raw": dict.fromkeys(studies.DIMENSIONS, 1 + 6 * level),
            }
        for dimension in studies.DIMENSIONS:
            selections[dimension + "_1d"] = "calibration"
        self.store.persist(records)
        session_id, state = self.start_speech_check_session(selections=selections)
        experiment_id = self.store.get("sessions", session_id)["experiment_id"]
        if single_demo:
            # Experiments opened before the second demo was introduced froze one demo.
            records = self.store.records()
            for role in ("valence_1d", "arousal_1d", "dominance_1d"):
                records["experiments", experiment_id]["onboarding_items"][role][1]["purpose"] = "practice"
            self.store.persist(records)
        items = self.store.get("experiments", experiment_id)["onboarding_items"]["speech_check"]
        answers = {item["clip_id"]: item["audio_type"] for item in items}
        state = self.onboarding_action(session_id, state, "begin")
        for _ in range(3):
            clip_id = self.store.get("sessions", session_id)["onboarding"]["trial"]["clip_id"]
            state = self.listen_to_check(session_id, state)
            state = self.onboarding_action(session_id, state, "answer", audio_type=answers[clip_id])
        for intro in ("equipment_confirmed", "sam_intro"):
            self.assertEqual(state["stage"], intro)
            self.assertFalse(state.get("demonstrations"))
            with self.assertRaises(ValueError):
                self.onboarding_action(session_id, state, "begin")
            state = self.onboarding_action(session_id, state, "continue")
        self.assertEqual(state["stage"], "valence_1d")
        return session_id, state

    def test_1d_reference_visibility_numeric_bounds_and_examples_handoff(self):
        with TestClient(main.app) as client:
            session_id, state = self.start_dimension_session()
            url = f"/api/sessions/{session_id}"
            for dimension, reference, lower, upper, score in (
                ("valence", 3.5, 2.5, 4.5, 4.5),
                ("arousal", 1.0, 1.0, 2.0, 2.0),
                ("dominance", 5.0, 4.0, 5.0, 4.0),
            ):
                with self.subTest(dimension=dimension):
                    self.assertEqual(state["stage"], dimension + "_1d")
                    demos = state["demonstrations"]
                    self.assertEqual([(d["label"], d["reference_score"]) for d in demos],
                                     [("high", 4.5), ("low", 1.5)])
                    self.assertEqual([client.get(d["audio_url"]).content for d in demos], [b"audio-1", b"low"])
                    with self.assertRaises(ValueError):
                        self.onboarding_action(session_id, state, "continue")
                    # Both examples are independently playable, including low first and replay.
                    state = self.listen_to_check(session_id, state, demo_index=1)
                    self.assertEqual([d["playback"] for d in state["demonstrations"]], ["ready", "ended"])
                    with self.assertRaises(ValueError):
                        self.onboarding_action(session_id, state, "continue")
                    playing = self.onboarding_action(session_id, state, "play", demo_index=0)
                    with self.assertRaises(ValueError):
                        self.onboarding_action(session_id, playing, "play", demo_index=1)
                    with self.assertRaises(ValueError):
                        self.onboarding_action(session_id, playing, "ended", demo_index=0)
                    with patch.object(onboarding, "datetime", wraps=datetime) as clock:
                        clock.now.return_value = datetime.now(timezone.utc) + timedelta(minutes=1)
                        state = self.onboarding_action(session_id, playing, "ended", demo_index=0)
                    state = self.listen_to_check(session_id, state, demo_index=1)
                    practice = self.onboarding_action(session_id, state, "continue")
                    self.assertFalse(practice.get("demonstrations"))
                    self.assertEqual(client.get(demos[0]["audio_url"]).status_code, 404)
                    self.assertEqual(practice["stage"], "1d_practice")
                    with self.assertRaises(ValueError):
                        self.onboarding_action(session_id, practice, "answer", score=score)
                    practice = self.listen_to_check(session_id, practice)
                    self.assertNotIn("reference_score", practice)
                    self.assertNotIn("feedback", practice)
                    if dimension == "valence":
                        for invalid in (True, "4.5", 3.25, 0.5, 5.5):
                            response = client.post(url + "/onboarding", json={
                                "action": "answer", "version": practice["version"], "score": invalid,
                            })
                            self.assertIn(response.status_code, (400, 422), response.text)
                        self.assertEqual(client.get(url).json()["onboarding"], practice)
                    feedback = self.onboarding_action(session_id, practice, "answer", score=score)
                    self.assertEqual(feedback["stage"], "1d_feedback")
                    self.assertEqual(feedback["reference_score"], reference)
                    self.assertEqual(feedback["feedback"], {
                        "selected": score, "reference": reference, "lower": lower, "upper": upper,
                        "passed": True, "margin": 0,
                    })
                    self.assertEqual(self.onboarding_action(session_id, practice, "answer", score=score), feedback)
                    state = self.onboarding_action(session_id, feedback, "continue")
            self.assertEqual(state["stage"], "examples_intro")
            self.assertNotIn("trial", state)
            self.assertNotIn("example", state)
            self.assertIsNone(client.get(url).json()["clip"])
            self.assertEqual(client.post(url + "/ratings", json={
                "position": 0, "values": dict.fromkeys(studies.DIMENSIONS, 3),
            }).status_code, 400)
            self.assertEqual(self.store.list("participants"), [])

    def test_frozen_single_demo_still_reaches_unheard_practice(self):
        session_id, state = self.start_dimension_session(single_demo=True)
        self.assertEqual(len(state["demonstrations"]), 1)
        state = self.listen_to_check(session_id, state, demo_index=0)
        state = self.onboarding_action(session_id, state, "continue")
        self.assertEqual(state["stage"], "1d_practice")
        self.assertNotIn("reference_score", state)

    def finish_single_dimension_practice(self, session_id, state):
        for score in (3.5, 1, 5):
            for index in range(len(state["demonstrations"])):
                state = self.listen_to_check(session_id, state, demo_index=index)
            state = self.onboarding_action(session_id, state, "continue")
            state = self.listen_to_check(session_id, state)
            state = self.onboarding_action(session_id, state, "answer", score=score)
            state = self.onboarding_action(session_id, state, "continue")
        self.assertEqual(state["stage"], "examples_intro")
        return state

    def test_full_examples_follow_saved_order_and_require_listening(self):
        with TestClient(main.app) as client:
            session_id, state = self.start_dimension_session()
            url = f"/api/sessions/{session_id}"
            # A later edit to the live pack must not change an open experiment's examples.
            pack = self.store.get("packs", "pack-1")
            pack["items"].reverse()
            self.store.save("packs", pack)
            intro = self.finish_single_dimension_practice(session_id, state)
            self.assertNotIn("trial", intro)
            with self.assertRaises(ValueError):
                self.onboarding_action(session_id, intro, "play")
            state = self.onboarding_action(session_id, intro, "continue")
            self.assertEqual(self.onboarding_action(session_id, intro, "continue"), state)

            targets = [dict.fromkeys(studies.DIMENSIONS, 4.5), {"valence": 3.5, "arousal": 1, "dominance": 5}]
            for number, expected in enumerate(targets, start=1):
                self.assertEqual(state["stage"], "examples")
                self.assertEqual(state["example"], {"number": number, "total": 2, "reference_scores": expected})
                audio_url = state["trial"]["audio_url"]
                self.assertEqual(client.get(audio_url).content, f"audio-{number}".encode())
                with self.assertRaises(ValueError):
                    self.onboarding_action(session_id, state, "continue")
                state = self.listen_to_check(session_id, state)
                with self.assertRaises(ValueError):
                    self.onboarding_action(session_id, state, "answer", score=4)
                if number == 1:
                    # Replaying the current example leaves its position and scores intact.
                    replayed = self.listen_to_check(session_id, state)
                    self.assertEqual(replayed["example"], state["example"])
                    self.assertEqual(replayed["trial"]["audio_url"], audio_url)
                    state = replayed
                previous = state
                state = self.onboarding_action(session_id, previous, "continue")
                self.assertEqual(self.onboarding_action(session_id, previous, "continue"), state)
                self.assertEqual(client.get(audio_url).status_code, 404)

            self.assertEqual(state["stage"], "calibration_3d")
            self.assertNotIn("example", state)
            self.assertNotIn("trial", state)
            self.assertIsNone(client.get(url).json()["clip"])
            self.assertEqual(client.post(url + "/ratings", json={
                "position": 0, "values": dict.fromkeys(studies.DIMENSIONS, 4),
            }).status_code, 400)
            self.assertEqual(self.store.list("participants"), [])

    def start_combined_calibration(self):
        session_id, state = self.start_dimension_session()
        intro = self.finish_single_dimension_practice(session_id, state)
        state = self.onboarding_action(session_id, intro, "continue")
        for _ in range(state["example"]["total"]):
            state = self.listen_to_check(session_id, state)
            state = self.onboarding_action(session_id, state, "continue")
        self.assertEqual(state["stage"], "calibration_3d")
        return session_id, self.onboarding_action(session_id, state, "begin")

    def test_impossible_three_clip_gate_is_reported_before_participant_starts(self):
        selections = self.onboarding_packs()
        records = self.store.records()
        # Two catalog names for one recording can occur in older handcrafted packs.
        records["clips", "clip-3"] = {**records["clips", "clip-1"], "id": "clip-3"}
        self.store.persist(records)
        experiment = self.open(onboarding_packs=selections)
        with self.assertRaisesRegex(ValueError, "three distinct recordings"):
            self.start(experiment)
        self.assertEqual(self.store.list("sessions"), [])

    def test_combined_calibration_requires_three_numeric_sam_ratings_after_listening(self):
        with TestClient(main.app) as client:
            session_id, state = self.start_combined_calibration()
            url = f"/api/sessions/{session_id}"
            scores = dict.fromkeys(studies.DIMENSIONS, 3)
            with self.assertRaises(ValueError):
                self.onboarding_action(session_id, state, "answer", scores=scores)
            state = self.listen_to_check(session_id, state)
            invalid = [{"valence": 3, "arousal": 3}, {**scores, "extra": 2}]
            invalid.extend({**scores, "dominance": v} for v in (True, "3", None, 0.5, 5.5, 3.25))
            for bad_scores in invalid:
                with self.subTest(scores=bad_scores):
                    response = client.post(url + "/onboarding", json={
                        "action": "answer", "version": state["version"], "scores": bad_scores,
                    })
                    self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual(client.get(url).json()["onboarding"], state)
            self.assertEqual(state["correct"], 0)
            self.assertNotIn("reference", json.dumps(state))
            studies.initialize()
            self.assertEqual(self.store.list("sessions"), [])
            self.assertEqual(self.store.list("participants"), [])

    def test_combined_calibration_counts_distinct_passes_and_retries_unpassed_clips(self):
        with TestClient(main.app) as client:
            session_id, state = self.start_combined_calibration()
            url = f"/api/sessions/{session_id}"
            expected = {
                b"low": (1.5, 1.5, 1.5), b"audio-1": (4.5, 4.5, 4.5),
                b"audio-2": (3.5, 1, 5), b"audio-3": (3.5, 1, 5),
            }
            seen, passed = set(), set()
            for attempt, in_range in enumerate((2, 1, 3, 0, 2)):
                if attempt == 4:
                    self.assertEqual(seen, set(expected))
                    self.assertEqual(state["stage"], "3d_exhausted")
                    state = self.onboarding_action(session_id, state, "restart")
                    self.assertEqual((state["stage"], state["correct"]), ("calibration_3d", 2))
                    state = self.onboarding_action(session_id, state, "begin")
                self.assertEqual(state["stage"], "3d_practice")
                self.assertNotIn("reference", json.dumps(state))
                self.assertNotIn("combined_feedback", state)
                audio_url = state["trial"]["audio_url"]
                audio = client.get(audio_url).content
                if attempt < 4:
                    self.assertNotIn(audio, seen)
                self.assertNotIn(audio, passed)
                seen.add(audio)
                scores = {}
                for index, (dimension, target) in enumerate(zip(studies.DIMENSIONS, expected[audio])):
                    # Hit exactly the inclusive boundary, or miss it by a half-point.
                    distance = 1 if index < in_range else 1.5
                    scores[dimension] = target + distance if target <= 3 else target - distance
                state = self.listen_to_check(session_id, state)
                feedback = self.onboarding_action(session_id, state, "answer", scores=scores)
                self.assertEqual(self.onboarding_action(session_id, state, "answer", scores=scores), feedback)
                self.assertEqual(feedback["stage"], "3d_feedback")
                marks = feedback["combined_feedback"]
                self.assertEqual(marks["passed"], in_range >= 2)
                if marks["passed"]:
                    passed.add(audio)
                self.assertEqual(feedback["correct"], len(passed))
                for index, dimension in enumerate(studies.DIMENSIONS):
                    mark = marks["dimensions"][dimension]
                    self.assertEqual((mark["selected"], mark["reference"], mark["passed"]),
                                     (scores[dimension], expected[audio][index], index < in_range))
                self.assertEqual(client.get(audio_url).status_code, 404)
                state = self.onboarding_action(session_id, feedback, "continue")
            self.assertEqual(state["stage"], "collection_intro")
            self.assertIsNone(client.get(url).json()["clip"])
            self.assertEqual(client.post(url + "/ratings", json={
                "position": 0, "values": dict.fromkeys(studies.DIMENSIONS, 3),
            }).status_code, 400)
            self.assertEqual(self.store.list("participants"), [])

    def test_collection_begin_orders_named_ratings_and_completes_enriched_run(self):
        with TestClient(main.app) as client:
            session_id, state = self.start_combined_calibration()
            url = f"/api/sessions/{session_id}"
            for _ in range(3):
                state = self.listen_to_check(session_id, state)
                trial = self.store.get("sessions", session_id)["onboarding"]["trial"]
                state = self.onboarding_action(session_id, state, "answer", scores=trial["reference_scores"])
                state = self.onboarding_action(session_id, state, "continue")

            self.assertEqual(state["stage"], "collection_intro")
            self.assertEqual(client.post(url + "/play", json={"position": 0}).status_code, 400)
            # Previously opened eight-pack experiments can still carry a fixed input_order.
            protocol = self.store.get("experiments", client.get(url).json()["experiment"]["id"])
            protocol["input_order"] = "fixed"
            self.store.save("experiments", protocol)
            begin = {"action": "begin", "version": state["version"]}
            stale = {**begin, "version": state["version"] - 1}
            self.assertEqual(client.post(url + "/onboarding", json=stale).status_code, 400)
            orders = [["arousal", "dominance", "valence"], ["dominance", "valence", "arousal"]]
            with patch.object(studies.random, "SystemRandom") as rng:
                rng.return_value.choice.side_effect = orders
                response = client.post(url + "/onboarding", json=begin)
                self.assertEqual(response.status_code, 200, response.text)
                session = response.json()
                self.assertEqual(session["total"], len(orders))
                self.assertNotIn("onboarding", session)
                self.assertEqual(client.post(url + "/onboarding", json=begin).json(), session)

            for position, order in enumerate(orders):
                self.assertEqual(session["dimension_order"], order)
                self.assertEqual(session["clip"]["id"], f"clip-{position + 1}")
                self.assertNotIn("reference", json.dumps(session["clip"]))
                with patch.object(studies, "timestamp", return_value="2000-01-01T00:00:00+00:00"):
                    played = client.post(url + "/play", json={"position": position}).json()
                self.assertEqual(played["dimension_order"], order)
                values = {"valence": 4.5 - position, "arousal": 2 + position, "dominance": 1}
                rating = {"position": position, "values": values}
                self.assertEqual(client.post(url + "/ratings", json=rating).status_code, 400)
                ended = client.post(url + "/ended", json={"position": position}).json()
                self.assertEqual(ended["dimension_order"], order)
                session = client.post(url + "/ratings", json=rating).json()
                self.assertEqual(session["position"], position + 1)
                self.store.rebuild()
                self.assertEqual(client.post(url + "/ratings", json=rating).json(), session)
                self.assertEqual(client.get(url).json(), session)
                saved = self.store.get("participants", f"{session_id}-{position}")
                self.assertEqual((saved["raw"], saved["dimension_order"]), (values, order))

            self.assertIsNotNone(session["completed_at"])
            self.assertIsNone(session["clip"])
            self.assertEqual(client.post(url + "/discard").status_code, 400)
            rows = analysis.comparison(session["experiment"]["id"], kind="participant")["rows"]
            self.assertEqual({row["clip_id"] for row in rows}, {"clip-1", "clip-2"})
            self.assertEqual(len(rows), len(orders))

    def test_1d_misses_use_unheard_practice_then_restart_current_dimension(self):
        session_id, state = self.start_dimension_session()

        def practice_after_demo(intro):
            for index in range(len(intro["demonstrations"])):
                intro = self.listen_to_check(session_id, intro, demo_index=index)
            return self.onboarding_action(session_id, intro, "continue")

        practice = self.listen_to_check(session_id, practice_after_demo(state))
        passed = self.onboarding_action(session_id, practice, "answer", score=2.5)
        state = self.onboarding_action(session_id, passed, "continue")
        self.assertEqual(state["stage"], "arousal_1d")
        state = practice_after_demo(state)
        used = set()
        for _ in range(2):
            self.assertEqual(state["stage"], "1d_practice")
            clip_id = self.store.get("sessions", session_id)["onboarding"]["trial"]["clip_id"]
            self.assertNotIn(clip_id, used | {"clip-1"})
            used.add(clip_id)
            state = self.listen_to_check(session_id, state)
            state = self.onboarding_action(session_id, state, "answer", score=3.5)
            self.assertEqual((state["feedback"]["passed"], state["feedback"]["margin"]), (False, 1.5))
            state = self.onboarding_action(session_id, state, "continue")
        self.assertEqual(used, {"clip-2", "clip-3"})
        self.assertEqual(state["stage"], "1d_exhausted")
        state = self.onboarding_action(session_id, state, "restart")
        self.assertEqual(state["stage"], "arousal_1d")
        practice = self.listen_to_check(session_id, practice_after_demo(state))
        passed = self.onboarding_action(session_id, practice, "answer", score=1)
        self.assertEqual(self.onboarding_action(session_id, passed, "continue")["stage"], "dominance_1d")
        self.assertEqual(self.store.list("participants"), [])

    def test_experiment_lock_close_and_frozen_scores(self):
        experiment = self.open()
        with self.assertRaisesRegex(ValueError, "Close the open"):
            self.open()
        with self.assertRaisesRegex(ValueError, "Finish or discard"):
            session = self.start(experiment)
            studies.close_experiment(experiment["id"])
        with self.assertRaisesRegex(ValueError, "Finish or discard"):
            self.start(experiment)
        newer = self.prediction("clip-1", "wav2vec2", "new", 0.9)
        self.store.save("predictions", newer)
        result = analysis.comparison(experiment["id"])
        self.assertEqual(len(result["rows"]), 6)
        self.assertNotIn(newer["id"], {row["record_id"] for row in result["rows"]})
        self.complete(session)
        closed = studies.close_experiment(experiment["id"])
        self.assertEqual(closed["status"], "closed")
        self.assertEqual(studies.close_experiment(experiment["id"]), closed)
        with self.assertRaisesRegex(ValueError, "Open an experiment"):
            self.start(closed)
        next_experiment = self.open()
        self.assertNotEqual(next_experiment["id"], experiment["id"])
        next_rows = analysis.comparison(next_experiment["id"])["rows"]
        self.assertIn(newer["id"], {row["record_id"] for row in next_rows})
        self.assertEqual(len(next_rows), 6)
        self.assertEqual(len(analysis.comparison(experiment["id"])["rows"]), 8)

    def test_reopen_preserves_protocol_scores_and_completed_ratings(self):
        experiment = self.open(instructions="Keep this protocol", max_plays=2)
        completed = self.complete(self.start(experiment))
        studies.close_experiment(experiment["id"])
        newer = self.prediction("clip-1", "wav2vec2", "new", 0.9)
        self.store.save("predictions", newer)
        expected = copy.deepcopy(self.store.records())
        expected[("experiments", experiment["id"])].update(status="open", closed_at=None)
        with TestClient(main.app) as client:
            response = client.post(f"/api/experiments/{experiment['id']}/reopen")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), expected[("experiments", experiment["id"])])
            self.store.rebuild()
            self.assertEqual(self.store.records(), expected)
            self.assertEqual(client.post(f"/api/experiments/{experiment['id']}/reopen").json(),
                             response.json())
        self.assertEqual(self.store.records(), expected)
        result = analysis.comparison(experiment["id"])
        self.assertEqual(len(result["rows"]), 8)
        self.assertNotIn(newer["id"], {row["record_id"] for row in result["rows"]})
        self.assertIn(completed["id"], result["sessions"])
        next_session = self.complete(self.start(experiment))
        self.assertEqual(next_session["experiment"]["instructions"], "Keep this protocol")
        self.assertEqual(next_session["experiment"]["max_plays"], 2)
        self.assertEqual(len(analysis.comparison(experiment["id"])["rows"]), 10)
        self.assertEqual(studies.close_experiment(experiment["id"])["status"], "closed")

    def test_reopen_rejects_another_open_experiment_and_missing_record(self):
        experiment = self.open()
        studies.close_experiment(experiment["id"])
        other = self.open()
        before = self.store.records()
        with TestClient(main.app) as client:
            response = client.post(f"/api/experiments/{experiment['id']}/reopen")
            self.assertEqual(response.status_code, 400)
            self.assertIn("Close the open experiment", response.json()["detail"])
            self.assertEqual(client.post("/api/experiments/missing/reopen").status_code, 404)
        self.assertEqual(self.store.records(), before)
        studies.close_experiment(other["id"])
        self.assertEqual(studies.reopen_experiment(experiment["id"])["status"], "open")

    def test_concurrent_reopens_leave_exactly_one_experiment_open(self):
        first = self.open()
        studies.close_experiment(first["id"])
        second = self.open()
        studies.close_experiment(second["id"])
        with ThreadPoolExecutor(max_workers=2) as executor:
            attempts = [executor.submit(studies.reopen_experiment, experiment["id"])
                        for experiment in (first, second)]
            results = [attempt.exception() for attempt in attempts]
        self.assertEqual(sum(result is None for result in results), 1)
        self.assertEqual(sum(isinstance(result, ValueError) for result in results), 1)
        self.assertEqual(sum(experiment["status"] == "open"
                             for experiment in self.store.list("experiments")), 1)

    def test_missing_model_prevents_open(self):
        records = self.store.records()
        del records[("predictions", "prediction-clip-2-whisper-old")]
        self.store.persist(records)
        with self.assertRaisesRegex(ValueError, "all three model scores"):
            self.open()

    def test_listening_and_rating_are_separate_including_replay(self):
        session = self.start(self.open(max_plays=2))
        request = RatingInput(position=0, values=dict.fromkeys(studies.DIMENSIONS, 4))
        with self.assertRaisesRegex(ValueError, "Listen to the complete"):
            studies.submit_rating(session["id"], request)
        studies.start_playback(session["id"], 0)
        with self.assertRaisesRegex(ValueError, "Listen to the complete"):
            studies.finish_playback(session["id"], 0)
        with self.assertRaisesRegex(ValueError, "Finish the current listen"):
            studies.start_playback(session["id"], 0)
        saved = self.store.get("sessions", session["id"])
        saved["playback"]["0"]["started_at"] = "2000-01-01T00:00:00+00:00"
        self.store.save("sessions", saved)
        studies.finish_playback(session["id"], 0)
        with patch.object(studies, "timestamp", return_value="2000-01-01T00:00:00+00:00"):
            studies.start_playback(session["id"], 0)
        with self.assertRaisesRegex(ValueError, "Listen to the complete"):
            studies.submit_rating(session["id"], request)
        studies.finish_playback(session["id"], 0)
        first = studies.submit_rating(session["id"], request)
        self.assertEqual(studies.submit_rating(session["id"], request), first)
        changed = RatingInput(position=0, values=dict.fromkeys(studies.DIMENSIONS, 5))
        with self.assertRaisesRegex(ValueError, "cannot be modified"):
            studies.submit_rating(session["id"], changed)

    def test_only_complete_participants_contribute_and_discard_is_idempotent(self):
        experiment = self.open()
        session = self.start(experiment)
        self.answer(session, 0)
        self.assertFalse(any(row["kind"] == "participant"
                             for row in analysis.comparison(experiment["id"])["rows"]))
        models = copy.deepcopy(self.store.list("predictions"))
        studies.discard_session(session["id"])
        studies.discard_session(session["id"])
        self.assertEqual(self.store.list("participants"), [])
        self.assertEqual(self.store.list("predictions"), models)
        replacement = self.start(experiment)
        self.assertEqual(replacement["dimension_order"], session["dimension_order"])
        self.complete(replacement)
        rows = analysis.comparison(experiment["id"])["rows"]
        self.assertEqual(sum(row["kind"] == "participant" for row in rows), 2)
        with self.assertRaisesRegex(ValueError, "cannot be discarded"):
            studies.discard_session(replacement["id"])

    def test_optional_demographics_travel_with_shared_session_records(self):
        with TestClient(main.app) as client:
            experiment = self.open()
            payload = {"experiment_id": experiment["id"], "participant": "Participant"}
            for invalid in ({"age": -1}, {"age": 20.5}, {"sex": "Unknown"}):
                response = client.post("/api/sessions", json={**payload, **invalid})
                self.assertEqual(response.status_code, 422)

            answers = ({}, {"age": 21}, {"sex": "Female"}, {"age": 22, "sex": "Male"})
            expected_demographics = {}
            for demographics in answers:
                response = client.post("/api/sessions", json={**payload, **demographics})
                self.assertEqual(response.status_code, 200)
                session = response.json()
                self.assertNotIn("age", session)
                self.assertNotIn("sex", session)
                self.complete(session)
                expected_demographics[session["id"]] = demographics

            response = client.post("/api/sessions", json={**payload, "age": 20, "sex": "Male"})
            self.assertEqual(response.status_code, 200)
            studies.discard_session(response.json()["id"])

            snapshot = self.store.runtime / "snapshot.zip"
            self.store.snapshot(snapshot)
            restored = Store(self.store.runtime / "restored", self.store.runtime / "qa")
            with ZipFile(snapshot) as archive:
                archive.extractall(restored.data)
            restored.rebuild()
            with patch.object(analysis, "store", restored):
                result = client.get(f"/api/analysis/{experiment['id']}")
            self.assertEqual(result.status_code, 200)
            sessions = result.json()["sessions"]
            self.assertEqual(sessions.keys(), expected_demographics.keys())
            for session_id, demographics in expected_demographics.items():
                self.assertEqual(
                    {key: value for key, value in sessions[session_id].items()
                     if key in {"age", "sex"}},
                    demographics,
                )

            studies.delete_experiment(experiment["id"])
            self.assertEqual(self.store.list("sessions"), [])

    def test_six_question_orders_cycle_after_completed_participants(self):
        experiment = self.open()
        # Experiments saved before input-order configuration keep their protocol.
        del experiment["input_order"]
        self.store.save("experiments", experiment)
        orders = []
        for _ in range(7):
            session = self.start(experiment)
            orders.append(tuple(session["dimension_order"]))
            self.complete(session)
        self.assertEqual(set(orders[:6]), set(studies.QUESTION_ORDERS))
        self.assertEqual(orders[0], orders[6])

    def test_clip_and_input_order_are_independent_and_persisted(self):
        for clip_order in ("fixed", "random"):
            for input_order in ("fixed", "random"):
                with self.subTest(clip_order=clip_order, input_order=input_order):
                    with TestClient(main.app) as client:
                        response = client.post("/api/experiments", json={
                            "name": "Order test", "pack_id": "pack-1",
                            "order": clip_order, "input_order": input_order,
                        })
                        self.assertEqual(response.status_code, 200)
                        experiment = response.json()
                        self.assertEqual(experiment["input_order"], input_order)
                        self.store.rebuild()
                        self.assertEqual(self.store.get("experiments", experiment["id"])[
                            "input_order"], input_order)
                        with patch.object(studies.random, "SystemRandom") as rng:
                            rng.return_value.shuffle.side_effect = lambda items: items.reverse()
                            for _ in range(2):
                                session = self.start(experiment)
                                expected_clips = ["clip-1", "clip-2"]
                                expected_dimensions = list(studies.DIMENSIONS)
                                if clip_order == "random":
                                    expected_clips.reverse()
                                if input_order == "random":
                                    expected_dimensions.reverse()
                                saved = self.store.get("sessions", session["id"])
                                self.assertEqual(saved["order"], expected_clips)
                                self.assertEqual(session["dimension_order"], expected_dimensions)
                                for position in range(session["total"]):
                                    session = self.answer(session, position)
                                    self.store.rebuild()
                                    response = client.get(f"/api/sessions/{session['id']}")
                                    self.assertEqual(response.status_code, 200)
                                    self.assertEqual(response.json()["dimension_order"],
                                                     expected_dimensions)
                            # Each enabled order is shuffled only once per new run.
                            self.assertEqual(rng.return_value.shuffle.call_count,
                                             2 * ((clip_order == "random") +
                                                  (input_order == "random")))
                        studies.close_experiment(experiment["id"])

    def test_input_order_defaults_to_fixed_and_rejects_invalid_options(self):
        experiment = self.open()
        self.assertEqual(experiment["input_order"], "fixed")
        for _ in range(2):
            session = self.start(experiment)
            self.assertEqual(session["dimension_order"], list(studies.DIMENSIONS))
            self.complete(session)
        before = self.store.records()
        with TestClient(main.app) as client:
            for invalid in ("unknown", None, True, ["valence", "arousal", "dominance"]):
                response = client.post("/api/experiments", json={
                    "name": "Invalid", "pack_id": "pack-1", "input_order": invalid,
                })
                self.assertEqual(response.status_code, 422)
        self.assertEqual(self.store.records(), before)

    def test_startup_closes_legacy_but_preserves_completed_ratings(self):
        experiment = self.open()
        completed = self.complete(self.start(experiment))
        interrupted = self.start(experiment)
        self.answer(interrupted, 0)
        records = self.store.records()
        legacy = records[("experiments", experiment["id"])]
        del legacy["status"]
        del legacy["comparison_items"]
        self.store.persist(records)
        studies.initialize()
        self.assertEqual(self.store.get("experiments", experiment["id"])["status"], "closed")
        self.assertEqual([session["id"] for session in self.store.list("sessions")], [completed["id"]])
        self.assertEqual(len(self.store.list("participants")), 2)
        before = self.store.records()
        studies.initialize()
        self.assertEqual(before, self.store.records())

    def test_explicit_purge_preserves_every_nonparticipant_record(self):
        experiment = self.open()
        self.complete(self.start(experiment))
        expected = {key: value for key, value in self.store.records().items()
                    if key[0] not in ("sessions", "participants")}
        self.assertEqual(self.store.purge_participants(), 3)
        self.assertEqual(self.store.records(), expected)
        self.assertEqual(self.store.purge_participants(), 0)

    def test_ready_subset_reuses_scores_without_runtime_or_new_batch(self):
        pack = self.store.get("packs", "pack-1")
        subset = {**pack, "id": "pack-subset", "items": pack["items"][:1]}
        self.store.save("packs", subset)
        with patch.object(inference, "model_status") as status, patch.object(inference, "start_run") as start:
            result = inference.prepare_pack(subset["id"])
        status.assert_not_called()
        start.assert_not_called()
        self.assertEqual(result["preparation"], {"status": "ready", "completed": 3, "total": 3})

    def test_prepare_route_and_delete_routes_use_current_lifecycle(self):
        client = TestClient(main.app)
        with patch.object(inference, "model_status") as status:
            prepared = client.post("/api/packs/pack-1/prepare")
        status.assert_not_called()
        self.assertEqual(prepared.status_code, 200)
        self.assertEqual(prepared.json()["preparation"]["status"], "ready")
        experiment = self.open()
        blocked = client.delete("/api/packs/pack-1")
        self.assertEqual(blocked.status_code, 400)
        self.assertIn(experiment["name"], blocked.json()["detail"])
        self.assertEqual(client.delete(f"/api/experiments/{experiment['id']}").status_code, 200)
        self.assertEqual(client.delete("/api/packs/pack-1").json(), {"deleted": "pack-1"})

    def test_delete_experiment_removes_its_responses_and_keeps_other_studies(self):
        experiment = self.open()
        self.complete(self.start(experiment))
        studies.close_experiment(experiment["id"])
        other = self.open()
        self.complete(self.start(other))
        self.answer(self.start(other), 0)
        before = self.store.records()
        removed_sessions = {
            record["id"] for (kind, _), record in before.items()
            if kind == "sessions" and record["experiment_id"] == other["id"]
        }
        studies.delete_experiment(other["id"])
        expected = {
            key: record for key, record in before.items()
            if key != ("experiments", other["id"])
            and not (key[0] == "sessions" and record["id"] in removed_sessions)
            and not (key[0] == "participants" and record["session_id"] in removed_sessions)
        }
        self.assertEqual(self.store.records(), expected)
        self.assertEqual(len(analysis.comparison(experiment["id"])["rows"]), 8)
        self.assertEqual(self.open()["status"], "open")

    def test_delete_pack_preserves_shared_audio_and_scores(self):
        pack = self.store.get("packs", "pack-1")
        self.store.save("packs", {**pack, "id": "pack-subset", "parent_pack_id": pack["id"]})
        self.store.save("runs", {
            "id": "run-finished", "pack_id": pack["id"], "created_at": "2026-01-02",
            "models": list(inference.MODELS), "status": "completed", "errors": [], "results": [],
        })
        before = self.store.records()
        catalog.delete_pack(pack["id"])
        self.assertEqual(self.store.records(), {
            key: record for key, record in before.items()
            if key not in (("packs", pack["id"]), ("runs", "run-finished"))
        })
        self.assertEqual(inference.prepare_pack("pack-subset")["preparation"]["status"], "ready")

    def test_delete_pack_waits_for_live_preparation_but_cleans_interrupted_runs(self):
        run = {
            "id": "run-current", "pack_id": "pack-1", "created_at": "2026-01-02",
            "models": list(inference.MODELS), "status": "running", "pid": os.getpid(),
            "errors": [], "results": [],
        }
        self.store.save("runs", run)
        before = self.store.records()
        with self.assertRaisesRegex(ValueError, "finish preparing"):
            catalog.delete_pack("pack-1")
        self.assertEqual(self.store.records(), before)
        run.pop("pid")
        self.store.save("runs", run)
        catalog.delete_pack("pack-1")
        self.assertEqual(self.store.list("runs"), [])
        self.assertEqual(self.store.list("packs"), [])

    def test_interrupted_experiment_deletion_keeps_parent_records_until_dependents_are_gone(self):
        experiment = self.open()
        self.complete(self.start(experiment))
        real_write = storage.atomic_csv

        def fail_second_clip(path, columns, rows):
            if path.name == "clip-2.csv":
                raise OSError("simulated disk failure")
            return real_write(path, columns, rows)

        with patch.object(storage, "atomic_csv", side_effect=fail_second_clip):
            with self.assertRaises(OSError):
                studies.delete_experiment(experiment["id"])
        records = self.store.records()
        for (kind, _), record in records.items():
            if kind == "participants":
                self.assertIn(("sessions", record["session_id"]), records)
            if kind == "sessions":
                self.assertIn(("experiments", record["experiment_id"]), records)
        studies.delete_experiment(experiment["id"])
        self.assertEqual(self.store.list("experiments"), [])
        self.assertEqual(self.store.list("sessions"), [])
        self.assertEqual(self.store.list("participants"), [])

    def import_audio_check(self, client):
        folder = Path(__file__).resolve().parents[2] / "data/audio/beeps-and-nonbeeps"
        trials = json.loads((folder / "answer-key.json").read_text())["trials"]
        csv = "clip_id,path,contains_beep\n" + "".join(
            f"{trial['file']},{trial['file']},{trial['contains_beep']}\n" for trial in trials
        )
        return client.post("/api/packs/import", json={
            "name": "Audio check", "dataset": "Test audio",
            "source_root": str(folder), "csv": csv, "non_speech": True,
        })

    def test_import_audio_check_keeps_silent_trials_and_skips_ser(self):
        client = TestClient(main.app)
        with patch.object(catalog, "DATA", self.store.data), \
             patch.object(catalog, "RUNTIME", self.store.runtime), \
             patch.object(inference, "start_run") as run:
            response = self.import_audio_check(client)
            self.assertEqual(response.status_code, 200, response.text)
            pack = response.json()
            self.assertEqual(pack["preparation"]["status"], "skipped")
            self.assertEqual(len(pack["items"]), 10)
            self.assertEqual(len({item["clip_id"] for item in pack["items"]}), 10)
            self.assertEqual(sum(item["contains_beep"] for item in pack["items"]), 5)
            detail = client.get(f"/api/packs/{pack['id']}").json()
            self.assertTrue(all(clip["reference"] is None for clip in detail["clips"]))
            silent = [clip for clip in detail["clips"] if not clip["contains_beep"]]
            self.assertEqual(len({clip["sha256"] for clip in silent}), 1)
            prepared = client.post(f"/api/packs/{pack['id']}/prepare").json()
            self.assertEqual(prepared["preparation"]["status"], "skipped")
            run.assert_not_called()
        with self.assertRaisesRegex(ValueError, "Model preparation is bypassed"):
            inference.start_run(RunInput(pack_id=pack["id"]))
        response = client.post("/api/experiments", json={
            "name": "Study", "pack_id": pack["id"],
        })
        self.assertEqual(response.status_code, 400)

    def test_select_clips_from_multiple_source_packs(self):
        client = TestClient(main.app)
        with patch.object(catalog, "DATA", self.store.data), \
             patch.object(catalog, "RUNTIME", self.store.runtime), \
             patch.object(inference, "start_run") as run:
            beep_pack = self.import_audio_check(client).json()
            trials = [
                next(item for item in beep_pack["items"] if item["contains_beep"]),
                next(item for item in beep_pack["items"] if not item["contains_beep"]),
            ]
            sources = [
                {"pack_id": beep_pack["id"], "clip_ids": [item["clip_id"] for item in trials]},
                {"pack_id": "pack-1", "clip_ids": ["clip-2"]},
            ]
            request = {"name": "Mixed audio check", "sources": sources}
            self.assertEqual(client.post("/api/packs/selection", json=request).status_code, 400)
            request["non_speech"] = True
            response = client.post("/api/packs/selection", json=request)
            self.assertEqual(response.status_code, 200, response.text)
            pack = response.json()
            self.assertEqual(pack["parent_pack_ids"], [beep_pack["id"], "pack-1"])
            self.assertEqual(pack["preparation"]["status"], "skipped")
            by_clip = {item["clip_id"]: item for item in pack["items"]}
            for trial in trials:
                self.assertEqual(by_clip[trial["clip_id"]], trial)
            self.assertEqual(by_clip["clip-2"]["reference_id"], "ref-2")
            run.assert_not_called()

            sources[1]["clip_ids"] = [trials[0]["clip_id"]]
            self.assertEqual(client.post("/api/packs/selection", json=request).status_code, 400)
            sources[1]["clip_ids"] = ["clip-missing"]
            self.assertEqual(client.post("/api/packs/selection", json=request).status_code, 400)

    def test_prepare_failure_retains_pack_scores_and_retries_same_pack(self):
        records = self.store.records()
        del records[("predictions", "prediction-clip-2-whisper-old")]
        self.store.persist(records)
        with patch.object(inference, "start_run", side_effect=ValueError("Install models")):
            result = inference.prepare_pack("pack-1")
        self.assertEqual(result["preparation"]["status"], "failed")
        self.assertEqual(result["preparation"]["completed"], 5)
        self.assertEqual(len(self.store.list("packs")), 1)

        def start(request, reuse_existing):
            self.assertTrue(reuse_existing)
            self.assertEqual(set(request.models), set(inference.MODELS))
            run = {"id": "run-1", "created_at": "2026-01-02", "pack_id": request.pack_id,
                   "models": request.models, "status": "running", "errors": [], "results": []}
            self.store.save("runs", run)
            return run

        with patch.object(inference, "start_run", side_effect=start):
            result = inference.prepare_pack("pack-1")
        self.assertEqual(result["preparation"]["status"], "processing")
        self.assertEqual(len(self.store.list("packs")), 1)
        self.assertEqual(len(self.store.list("predictions")), 5)

    def test_worker_only_computes_missing_model_clip(self):
        records = self.store.records()
        del records[("predictions", "prediction-clip-2-whisper-old")]
        records[("runs", "run-1")] = {
            "id": "run-1", "pack_id": "pack-1", "created_at": "2026-01-02",
            "models": list(inference.MODELS), "device": "cpu", "reuse_existing": True,
            "pid": os.getpid(), "status": "pending", "results": [], "errors": [], "checkpoints": {},
        }
        self.store.persist(records)
        fake_torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False),
                                     backends=SimpleNamespace(mps=SimpleNamespace(is_available=lambda: False)))
        assets = {"repositories": {name: {"revision": "test", "path": "/test"}
                                    for name in inference.MODELS}}
        with patch.dict("sys.modules", torch=fake_torch), \
             patch.object(worker, "DATA", self.store.data), \
             patch.object(worker, "installed_assets", return_value=assets), \
             patch.object(worker.importlib.metadata, "version", return_value="test"), \
             patch.object(worker.adapters, "load_adapter", return_value=lambda audio: [0.1, 0.2, 0.3]) as load, \
             patch.object(worker.adapters, "load_audio", return_value=[0.0]):
            worker.run_batch("run-1", registered=True)
        load.assert_called_once_with("whisper", "/test", "test", "cpu")
        run = self.store.get("runs", "run-1")
        self.assertEqual(run["status"], "completed")
        self.assertEqual(len(run["results"]), 6)
        self.assertEqual(sum(item["cached"] for item in run["results"]), 5)
        self.assertEqual(len(self.store.list("predictions")), 6)
        self.assertEqual(inference.preparation(self.store.get("packs", "pack-1"))["status"], "ready")


    def ready_final_response(self):
        experiment = self.open()
        session = self.start(experiment)
        self.answer(session, 0)
        with patch.object(studies, "timestamp", return_value="2000-01-01T00:00:00+00:00"):
            studies.start_playback(session["id"], 1)
        studies.finish_playback(session["id"], 1)
        request = RatingInput(position=1, values=dict.fromkeys(studies.DIMENSIONS, 4))
        return experiment, session, request

    def test_failed_final_rating_write_cannot_publish_completion(self):
        experiment, session, request = self.ready_final_response()
        real_write = storage.atomic_csv

        def fail_final_rating(path, columns, rows):
            if path.name == "clip-2.csv":
                raise OSError("simulated disk failure")
            return real_write(path, columns, rows)

        with patch.object(storage, "atomic_csv", side_effect=fail_final_rating):
            with self.assertRaises(OSError):
                studies.submit_rating(session["id"], request)
        saved = self.store.get("sessions", session["id"])
        self.assertIsNone(saved["completed_at"])
        self.assertEqual(saved["position"], 1)
        self.assertFalse(any(row["kind"] == "participant"
                             for row in analysis.comparison(experiment["id"])["rows"]))
        studies.initialize()
        self.assertEqual(self.store.list("sessions"), [])
        self.assertEqual(self.store.list("participants"), [])

    def test_failed_completion_marker_can_retry_after_all_ratings_are_durable(self):
        _, session, request = self.ready_final_response()
        real_write = storage.atomic_csv

        def fail_session_metadata(path, columns, rows):
            if path.name == "clip-1.csv":
                raise OSError("simulated disk failure")
            return real_write(path, columns, rows)

        with patch.object(storage, "atomic_csv", side_effect=fail_session_metadata):
            with self.assertRaises(OSError):
                studies.submit_rating(session["id"], request)
        self.assertEqual(len(self.store.list("participants")), 2)
        self.assertIsNone(self.store.get("sessions", session["id"])["completed_at"])
        retried = studies.submit_rating(session["id"], request)
        self.assertIsNotNone(retried["completed_at"])
        studies.initialize()
        self.assertEqual(len(self.store.list("sessions")), 1)
        self.assertEqual(len(self.store.list("participants")), 2)

    def test_invalid_old_completion_is_excluded_and_discarded_at_startup(self):
        experiment, session, _ = self.ready_final_response()
        saved = self.store.get("sessions", session["id"])
        saved.update(position=2, completed_at="2026-01-01")
        self.store.save("sessions", saved)
        self.assertFalse(any(row["kind"] == "participant"
                             for row in analysis.comparison(experiment["id"])["rows"]))
        with self.assertRaisesRegex(ValueError, "attempt is incomplete"):
            studies.session_view(session["id"])
        studies.initialize()
        self.assertEqual(self.store.list("sessions"), [])
        self.assertEqual(self.store.list("participants"), [])

    def test_interrupted_discard_does_not_leave_orphaned_ratings(self):
        session = self.complete(self.start(self.open()))
        saved = self.store.get("sessions", session["id"])
        saved.update(position=1, completed_at=None)
        self.store.save("sessions", saved)
        real_write = storage.atomic_csv

        def fail_second_clip(path, columns, rows):
            if path.name == "clip-2.csv":
                raise OSError("simulated disk failure")
            return real_write(path, columns, rows)

        with patch.object(storage, "atomic_csv", side_effect=fail_second_clip):
            with self.assertRaises(OSError):
                studies.discard_session(session["id"])
        records = self.store.records()
        for (kind, _), record in records.items():
            if kind == "participants":
                self.assertIn(("sessions", record["session_id"]), records)
        self.store.rebuild()
        studies.initialize()
        self.assertEqual(self.store.list("sessions"), [])
        self.assertEqual(self.store.list("participants"), [])

    def test_orphan_pending_run_can_be_retried(self):
        records = self.store.records()
        del records[("predictions", "prediction-clip-2-whisper-old")]
        records[("runs", "run-orphan")] = {
            "id": "run-orphan", "pack_id": "pack-1", "created_at": "2026-01-02",
            "models": list(inference.MODELS), "status": "pending", "errors": [], "results": [],
        }
        self.store.persist(records)
        with patch.object(inference, "start_run") as start:
            inference.prepare_pack("pack-1")
        start.assert_called_once()
        self.assertEqual(self.store.get("runs", "run-orphan")["status"], "interrupted")

    def test_status_reader_cannot_interrupt_launch_before_pid_save(self):
        launching = Event()
        release_launch = Event()
        reader_started = Event()
        fake_process = Mock(pid=os.getpid())
        fake_process.poll.return_value = None

        def launch(*args, **kwargs):
            launching.set()
            if not release_launch.wait(5):
                raise OSError("test launch timeout")
            return fake_process

        def read(run_id):
            reader_started.set()
            return inference.get_run(run_id)

        with patch.object(inference, "model_status", return_value={"installed": True}), \
             patch.object(inference, "RUNTIME", self.store.runtime), \
             patch.object(inference.subprocess, "Popen", side_effect=launch), \
             ThreadPoolExecutor(max_workers=2) as executor:
            try:
                started = executor.submit(inference.start_run, RunInput(pack_id="pack-1"), True)
                self.assertTrue(launching.wait(2))
                run_id = self.store.list("runs")[0]["id"]
                inspected = executor.submit(read, run_id)
                self.assertTrue(reader_started.wait(2))
                with self.assertRaises(TimeoutError):
                    inspected.result(timeout=0.1)
            finally:
                release_launch.set()
            run = started.result(timeout=2)
            observed = inspected.result(timeout=2)
            inference.PROCESSES.pop(run["id"], None)
        self.assertEqual(observed["status"], "pending")
        self.assertEqual(observed["pid"], fake_process.pid)

    def test_unregistered_child_cannot_revive_interrupted_run(self):
        run = {"id": "run-orphan", "pack_id": "pack-1", "created_at": "2026-01-02",
               "models": list(inference.MODELS), "status": "interrupted", "errors": [], "results": []}
        self.store.save("runs", run)
        with patch.object(worker, "installed_assets") as assets:
            worker.run_batch(run["id"], registered=True)
        assets.assert_not_called()
        self.assertEqual(self.store.get("runs", run["id"]), run)


if __name__ == "__main__":
    unittest.main()
