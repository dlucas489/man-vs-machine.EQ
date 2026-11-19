"""Calibration practice and worked examples using the selected human references."""

import math
import random

from .storage import identifier

NEXT_STAGE = {
    "valence_1d": "arousal_1d",
    "arousal_1d": "dominance_1d",
    "dominance_1d": "examples",
}


def sam_score(normalized):
    # All corpus scales have a normalized human aggregate. Project to the SAM
    # controls, then round ties upward to the nearest selectable half-point.
    return math.floor(2 * (1 + 4 * normalized) + 0.5) / 2


def make_trial(item, records, dimension=None):
    normalized = records[("reference", item["reference_id"])]["normalized"]
    trial = {"id": identifier("trial"), "clip_id": item["clip_id"], "playback": "ready"}
    if dimension is not None:
        trial["reference_score"] = sam_score(normalized[dimension])
    else:
        trial["reference_scores"] = {
            name: sam_score(normalized[name]) for name in ("valence", "arousal", "dominance")
        }
    return trial


def next_practice(state, items, records):
    if state["remaining_practice"]:
        item = items[state["remaining_practice"].pop()]
        state.update(stage="1d_practice", trial=make_trial(item, records, state["dimension"]))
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
            demonstrations.append(make_trial(item, records, dimension))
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


def show_example(state, index, experiment, records):
    items = experiment["onboarding_items"]["examples"]
    if index == len(items):
        state["stage"] = "calibration_3d"
        del state["trial"], state["example_number"], state["example_total"]
        return
    state.update(stage="examples", trial=make_trial(items[index], records), correct=0,
                 example_number=index + 1, example_total=len(items))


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
                del state["remaining_practice"], state["dimension"]
                show_example(state, 0, experiment, records)
            else:
                enter_lesson(state, following, experiment, records)
        else:
            next_practice(state, items, records)
    elif request.action == "restart" and stage == "1d_exhausted":
        enter_lesson(state, role, experiment, records)
    else:
        raise ValueError("Finish the current calibration step first")
