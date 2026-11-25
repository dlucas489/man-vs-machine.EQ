"""Participant onboarding stages preceding the study trials."""

import random
from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, model_validator

from . import calibration
from .schemas import Input
from .storage import identifier, timestamp

SOUND_CHECK_GOAL = 3
# Tone recordings in the bundled sound-check answer key.
SAMPLE_TRIALS = ("02", "04", "05", "07", "10")


def half_point(value: float) -> float:
    if not (2 * value).is_integer():
        raise ValueError("Choose a half-point on the 1–5 scale")
    return value


SamScore = Annotated[float, Field(strict=True, ge=1, le=5), AfterValidator(half_point)]


class SamRatings(Input):
    valence: SamScore
    arousal: SamScore
    dominance: SamScore


class OnboardingAction(Input):
    action: Literal["begin", "play", "ended", "answer", "restart", "continue"]
    version: int = Field(ge=0, strict=True)
    demo_index: int | None = Field(default=None, strict=True, ge=0, le=1)
    contains_beep: bool | None = Field(default=None, strict=True)
    score: SamScore | None = None
    scores: SamRatings | None = None

    @model_validator(mode="after")
    def answer_requires_choice(self):
        choices = sum(value is not None for value in (self.contains_beep, self.score, self.scores))
        if choices != (1 if self.action == "answer" else 0):
            raise ValueError("Submit exactly one choice when answering a trial")
        if self.demo_index is not None and self.action not in ("play", "ended"):
            raise ValueError("Select an example only for audio playback")
        return self


def welcome(assigned):
    sound_ids = {item["clip_id"] for item in assigned["sound_check"]}
    sample = next((number for number in SAMPLE_TRIALS
                   if f"clip-audio-check-trial-{number}" not in sound_ids), SAMPLE_TRIALS[0])
    return {"stage": "welcome", "version": 0, "correct": 0, "sample": sample}


def next_sound_trial(state):
    # The target is removed only when answered correctly. Each draw consumes a file.
    pool = state["pools"][state["targets"][-1]]
    if not pool:
        state["stage"] = "sound_exhausted"
        state.pop("trial", None)
        return
    state["trial"] = {
        "id": identifier("trial"), "clip_id": pool.pop(), "playback": "ready",
    }


def begin_sound_check(state, assigned):
    rng = random.SystemRandom()
    pools = {"tone": [], "silence": []}
    for item in assigned["sound_check"]:
        pools["tone" if item["contains_beep"] else "silence"].append(item["clip_id"])
    sample_id = f"clip-audio-check-trial-{state['sample']}"
    if sample_id in pools["tone"]:
        pools["tone"].remove(sample_id)
    splits = [tones for tones in range(1, SOUND_CHECK_GOAL)
              if len(pools["tone"]) >= tones and len(pools["silence"]) >= SOUND_CHECK_GOAL - tones]
    if not splits:
        raise ValueError("Sound Check needs three distinct clips including both tone and silence")
    tones = rng.choice(splits)
    for pool in pools.values():
        rng.shuffle(pool)
    targets = ["tone"] * tones + ["silence"] * (SOUND_CHECK_GOAL - tones)
    rng.shuffle(targets)
    state.update(stage="sound_check", pools=pools, targets=targets)
    next_sound_trial(state)


def answer_sound_trial(state, request):
    if request.contains_beep is None:
        raise ValueError("Choose tone or silence for Sound Check")
    answer = "tone" if request.contains_beep else "silence"
    correct = answer == state["targets"][-1]
    state["last_correct"] = correct
    if correct:
        state["targets"].pop()
        state["correct"] += 1
    if state["targets"]:
        next_sound_trial(state)
    else:
        del state["trial"], state["pools"], state["targets"]
        state["stage"] = "equipment_confirmed"


def update_playback(state, request, records):
    action = request.action
    demos = state.get("demonstrations")
    if demos is not None:
        if request.demo_index is None or request.demo_index >= len(demos):
            raise ValueError("Choose an example from the current lesson")
        if action == "play" and any(demo["playback"] == "playing" for demo in demos):
            raise ValueError("Finish the current example before playing another")
        trial = demos[request.demo_index]
    else:
        if request.demo_index is not None or "trial" not in state:
            raise ValueError("This audio is unavailable at the current step")
        trial = state["trial"]
    replayable = demos is not None or state["stage"] == "examples"
    can_play = trial["playback"] == "ready" or (replayable and trial["playback"] == "ended")
    if action == "play" and can_play:
        trial.update(playback="playing", started_at=timestamp())
    elif action == "ended" and trial["playback"] == "playing":
        duration = records[("clips", trial["clip_id"])]["duration"]
        elapsed = datetime.now(timezone.utc) - datetime.fromisoformat(trial["started_at"])
        minimum_seconds = max(0, duration - 0.5)
        if elapsed.total_seconds() < minimum_seconds:
            raise ValueError("Listen to the complete clip before answering")
        trial["playback"] = "ended"
    else:
        raise ValueError("Finish the current listening step first")


def apply_action(state, request, experiment, records):
    # A retried request can recover its response without consuming another recording.
    submitted = request.model_dump(exclude_none=True)
    if state.get("last_action") == submitted:
        return
    if request.version != state["version"]:
        raise ValueError("This onboarding step is no longer current")
    action = request.action
    stage = state["stage"]
    if action in ("play", "ended"):
        update_playback(state, request, records)
    elif "dimension" in state:
        calibration.step(state, request, experiment, records)
    elif stage in ("calibration_3d", "3d_practice", "3d_feedback", "3d_exhausted"):
        calibration.combined_step(state, request, experiment, records)
    elif action == "begin" and stage == "welcome":
        begin_sound_check(state, experiment["onboarding_items"])
    elif action == "continue" and stage == "equipment_confirmed":
        state["stage"] = "sam_intro"
    elif action == "continue" and stage == "sam_intro":
        calibration.enter_lesson(state, "valence_1d", experiment, records)
    elif action == "continue" and stage == "examples_intro":
        calibration.show_example(state, 0, experiment, records)
    elif action == "continue" and stage == "examples":
        if state["trial"]["playback"] != "ended":
            raise ValueError("Listen to the complete example before continuing")
        calibration.show_example(state, state["example_number"], experiment, records)
    elif action == "begin" and stage == "collection_intro":
        state["stage"] = "collection"
    elif action == "restart" and stage == "sound_exhausted":
        state.clear()
        state.update(welcome(experiment["onboarding_items"]))
    elif stage == "sound_check" and action == "answer":
        if state["trial"]["playback"] != "ended":
            raise ValueError("Finish the current listening step first")
        answer_sound_trial(state, request)
    else:
        raise ValueError("This action is unavailable at this onboarding stage")
    state.update(version=request.version + 1, last_action=submitted)


def participant_view(session):
    state = session["onboarding"]
    result = {key: state[key] for key in ("stage", "version", "correct")}
    if state["stage"] in ("sound_check", "equipment_confirmed"):
        result["sound_check_total"] = SOUND_CHECK_GOAL
    if state["stage"] == "welcome":
        result["preview_url"] = f"/api/sound-check/sample/{state['sample']}"
    if "last_correct" in state:
        result["last_correct"] = state["last_correct"]
    if "dimension" in state:
        result["dimension"] = state["dimension"]
    audio_base = f"/api/sessions/{session['id']}/onboarding/audio"
    if "demonstrations" in state:
        result["demonstrations"] = [
            {"label": demo["label"], "reference_score": demo["reference_score"],
             "playback": demo["playback"], "audio_url": f"{audio_base}/{demo['id']}"}
            for demo in state["demonstrations"]
        ]
    if state["stage"] == "1d_feedback":
        result["feedback"] = state["feedback"]
        result["reference_score"] = state["feedback"]["reference"]
    if state["stage"] == "3d_feedback":
        result["combined_feedback"] = state["combined_feedback"]
    if state["stage"] == "examples":
        result["example"] = {
            "number": state["example_number"], "total": state["example_total"],
            "reference_scores": state["trial"]["reference_scores"],
        }
    if "trial" in state:
        trial = state["trial"]
        result["trial"] = {
            "audio_url": f"{audio_base}/{trial['id']}",
            "playback": trial["playback"],
        }
    return result
