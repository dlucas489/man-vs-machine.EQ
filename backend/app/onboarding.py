"""Participant onboarding stages preceding the study trials."""

import random
from datetime import datetime, timezone
from typing import Literal

from pydantic import Field, model_validator

from .schemas import Input
from .storage import identifier, timestamp

# Tone recordings in the bundled sound-check answer key.
SAMPLE_TRIALS = ("02", "04", "05", "07", "10")


class OnboardingAction(Input):
    action: Literal["begin", "play", "ended", "answer", "restart"]
    version: int = Field(ge=0, strict=True)
    contains_beep: bool | None = Field(default=None, strict=True)

    @model_validator(mode="after")
    def answer_requires_choice(self):
        if (self.action == "answer") != (self.contains_beep is not None):
            raise ValueError("Submit a tone or silence choice only when answering")
        return self


def welcome(items):
    assigned = {item["clip_id"] for item in items}
    sample = next((number for number in SAMPLE_TRIALS
                   if f"clip-audio-check-trial-{number}" not in assigned), SAMPLE_TRIALS[0])
    return {"stage": "welcome", "version": 0, "correct": 0, "sample": sample}


def sound_trial(state):
    # The target is removed only when answered correctly. Each draw consumes a file.
    pool = state["pools"][state["targets"][-1]]
    if not pool:
        state["stage"] = "sound_exhausted"
        state.pop("trial", None)
        return
    state["trial"] = {
        "id": identifier("trial"), "clip_id": pool.pop(), "playback": "ready",
    }


def begin_sound_check(state, items):
    rng = random.SystemRandom()
    pools = {"tone": [], "silence": []}
    for item in items:
        pools["tone" if item["contains_beep"] else "silence"].append(item["clip_id"])
    # A bundled sample enters this pack only when all five bundled tones were
    # assigned. Four distinct tones then remain, enough for either split.
    sample_id = f"clip-audio-check-trial-{state['sample']}"
    if sample_id in pools["tone"]:
        pools["tone"].remove(sample_id)
    splits = [n for n in (2, 3)
              if len(pools["tone"]) >= n and len(pools["silence"]) >= 5 - n]
    if not splits:
        raise ValueError("Sound Check needs five distinct trials, with two or three of each type")
    tones = rng.choice(splits)
    for pool in pools.values():
        rng.shuffle(pool)
    targets = ["tone"] * tones + ["silence"] * (5 - tones)
    rng.shuffle(targets)
    state.update(stage="sound_check", pools=pools, targets=targets, heard=[])
    sound_trial(state)


def answer_sound_check(state, contains_beep):
    correct = contains_beep == (state["targets"][-1] == "tone")
    state["last_correct"] = correct
    if correct:
        state["targets"].pop()
        state["correct"] += 1
    if state["targets"]:
        sound_trial(state)
    else:
        state["stage"] = "speech_check"
        del state["trial"], state["pools"], state["targets"]


def apply_action(state, request, experiment, records):
    # A retried request can recover its response without consuming another recording.
    submitted = request.model_dump(exclude_none=True)
    if state.get("last_action") == submitted:
        return
    if request.version != state["version"]:
        raise ValueError("This onboarding step is no longer current")
    action = request.action
    stage = state["stage"]
    if action == "begin" and stage == "welcome":
        begin_sound_check(state, experiment["onboarding_items"]["sound_check"])
    elif action == "restart" and stage == "sound_exhausted":
        state.clear()
        state.update(welcome(experiment["onboarding_items"]["sound_check"]))
    elif stage == "sound_check":
        trial = state["trial"]
        if action == "play" and trial["playback"] == "ready":
            trial.update(playback="playing", started_at=timestamp())
            state["heard"].append(trial["clip_id"])
        elif action == "ended" and trial["playback"] == "playing":
            duration = records[("clips", trial["clip_id"])]["duration"]
            elapsed = datetime.now(timezone.utc) - datetime.fromisoformat(trial["started_at"])
            if elapsed.total_seconds() < max(0, duration - 0.5):
                raise ValueError("Listen to the complete clip before answering")
            trial["playback"] = "ended"
        elif action == "answer" and trial["playback"] == "ended":
            answer_sound_check(state, request.contains_beep)
        else:
            raise ValueError("Finish the current Sound Check step first")
    else:
        raise ValueError("This action is unavailable at this onboarding stage")
    state.update(version=request.version + 1, last_action=submitted)


def participant_view(session):
    state = session["onboarding"]
    result = {key: state[key] for key in ("stage", "version", "correct")}
    if state["stage"] == "welcome":
        result["preview_url"] = f"/api/sound-check/sample/{state['sample']}"
    if "last_correct" in state:
        result["last_correct"] = state["last_correct"]
    if state["stage"] == "sound_check":
        trial = state["trial"]
        result["trial"] = {
            "audio_url": f"/api/sessions/{session['id']}/onboarding/audio/{trial['id']}",
            "playback": trial["playback"],
        }
    return result
