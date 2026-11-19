"""One-dimensional practice against the experiment's selected human references."""

import math
import random

from .storage import identifier

NEXT_STAGE = {
    "valence_1d": "arousal_1d",
    "arousal_1d": "dominance_1d",
    "dominance_1d": "examples",
}


def make_trial(item, dimension, records):
    reference = records[("reference", item["reference_id"])]
    normalized = reference["normalized"][dimension]
    # All corpus scales have a normalized human aggregate. Project to the SAM
    # controls, then round ties upward to the nearest selectable half-point.
    target = math.floor(2 * (1 + 4 * normalized) + 0.5) / 2
    return {
        "id": identifier("trial"), "clip_id": item["clip_id"],
        "playback": "ready", "reference_score": target,
    }


def next_practice(state, items, records):
    if state["remaining_practice"]:
        item = items[state["remaining_practice"].pop()]
        state.update(stage="1d_practice", trial=make_trial(item, state["dimension"], records))
    else:
        state["stage"] = "1d_exhausted"


def enter_lesson(state, role, experiment, records):
    items = experiment["onboarding_items"][role]
    dimension = role.removesuffix("_1d")
    # A recording imported twice can have different catalog IDs in older packs.
    seen = set()
    demonstrations = []
    practice = []
    for index, item in enumerate(items):
        clip = records[("clips", item["clip_id"])]
        recording = clip.get("sha256") or item["clip_id"]
        if recording in seen:
            continue
        seen.add(recording)
        if item["purpose"] == "demo":
            demonstrations.append(make_trial(item, dimension, records))
        else:
            practice.append(index)

    demonstrations.sort(key=lambda trial: trial["reference_score"], reverse=True)
    contrasting = demonstrations[-1]["reference_score"] < 3 < demonstrations[0]["reference_score"]
    for trial in demonstrations:
        score = trial["reference_score"]
        if (contrasting or len(demonstrations) == 1) and score != 3:
            trial["label"] = "high" if score > 3 else "low"
        else:
            trial["label"] = "example"
    random.SystemRandom().shuffle(practice)
    state.pop("last_correct", None)
    state.update(stage=role, dimension=dimension, demonstrations=demonstrations,
                 remaining_practice=practice, correct=0)


def step(state, request, experiment, records):
    stage = state["stage"]
    role = f"{state['dimension']}_1d"
    items = experiment["onboarding_items"][role]
    if request.action in ("begin", "continue") and stage == role:
        if any(trial["playback"] != "ended" for trial in state["demonstrations"]):
            raise ValueError("Listen to each example before continuing")
        del state["demonstrations"]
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
            following = NEXT_STAGE[role]
            if following == "examples":
                state["stage"] = following
                del state["remaining_practice"], state["dimension"]
            else:
                enter_lesson(state, following, experiment, records)
        else:
            next_practice(state, items, records)
    elif request.action == "restart" and stage == "1d_exhausted":
        enter_lesson(state, role, experiment, records)
    else:
        raise ValueError("Finish the current calibration step first")
