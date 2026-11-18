"""One-dimensional practice against the experiment's selected human references."""

import math
import random

from .storage import identifier

NEXT_STAGE = {
    "valence_1d": "arousal_1d",
    "arousal_1d": "dominance_1d",
    "dominance_1d": "examples",
}


def dimension_for(state):
    stage = state["stage"]
    if stage in NEXT_STAGE:
        return stage.removesuffix("_1d")
    if stage in ("1d_demo", "1d_practice", "1d_feedback", "1d_exhausted"):
        return state["dimension"]
    return None


def show_clip(state, stage, item, records):
    reference = records[("reference", item["reference_id"])]
    normalized = reference["normalized"][state["dimension"]]
    # All corpus scales have a normalized human aggregate. Project to the SAM
    # controls, then round ties upward to the nearest selectable half-point.
    target = math.floor(2 * (1 + 4 * normalized) + 0.5) / 2
    state.update(stage=stage, trial={
        "id": identifier("trial"), "clip_id": item["clip_id"],
        "playback": "ready", "reference_score": target,
    })


def next_practice(state, items, records):
    if state["remaining_practice"]:
        item = items[state["remaining_practice"].pop()]
        show_clip(state, "1d_practice", item, records)
    else:
        state["stage"] = "1d_exhausted"


def practice_order(items, records):
    # A recording imported twice can have different catalog IDs in older packs.
    seen = set()
    practice = []
    for index, item in enumerate(items):
        clip = records[("clips", item["clip_id"])]
        recording = clip.get("sha256") or item["clip_id"]
        if index and recording not in seen:
            practice.append(index)
        seen.add(recording)
    random.SystemRandom().shuffle(practice)
    return practice


def step(state, request, experiment, records):
    stage = state["stage"]
    dimension = dimension_for(state)
    role = f"{dimension}_1d"
    items = experiment["onboarding_items"][role]
    if request.action == "begin" and stage == role:
        # The frozen pack assigns the first recording to demonstration.
        state.update(dimension=dimension, remaining_practice=practice_order(items, records), correct=0)
        state.pop("last_correct", None)
        show_clip(state, "1d_demo", items[0], records)
    elif request.action == "continue" and stage == "1d_demo" and state["trial"]["playback"] == "ended":
        del state["trial"]
        next_practice(state, items, records)
    elif request.action == "answer" and stage == "1d_practice" and state["trial"]["playback"] == "ended":
        if request.score is None:
            raise ValueError("Choose a score on the current SAM scale")
        target = state.pop("trial")["reference_score"]
        lower, upper = max(1, target - 1), min(5, target + 1)
        margin = max(lower - request.score, request.score - upper, 0)
        state.update(stage="1d_feedback", correct=int(margin == 0), feedback={
            "selected": request.score, "reference": target, "lower": lower, "upper": upper,
            "passed": margin == 0, "margin": margin,
        })
    elif request.action == "continue" and stage == "1d_feedback":
        feedback = state.pop("feedback")
        if feedback["passed"]:
            state["stage"] = NEXT_STAGE[role]
            del state["remaining_practice"], state["dimension"]
        else:
            next_practice(state, items, records)
    elif request.action == "restart" and stage == "1d_exhausted":
        state["stage"] = role
        del state["remaining_practice"], state["dimension"]
    else:
        raise ValueError("Finish the current calibration step first")
