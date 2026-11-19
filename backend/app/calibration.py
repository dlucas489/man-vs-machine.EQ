"""Calibration practice and worked examples using the selected human references."""

import math
import random

from .storage import identifier

NEXT_STAGE = {
    "valence_1d": "arousal_1d",
    "arousal_1d": "dominance_1d",
    "dominance_1d": "examples_intro",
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


def score_feedback(selected, reference):
    lower, upper = max(1, reference - 1), min(5, reference + 1)
    margin = max(lower - selected, selected - upper, 0)
    return {
        "selected": selected, "reference": reference, "lower": lower, "upper": upper,
        "passed": margin == 0, "margin": margin,
    }


def next_practice(state, items, records):
    dimension = state.get("dimension")
    if state["remaining_practice"]:
        item = items[state["remaining_practice"].pop()]
        state.update(stage="1d_practice" if dimension else "3d_practice",
                     trial=make_trial(item, records, dimension))
    else:
        state["stage"] = "1d_exhausted" if dimension else "3d_exhausted"


def distinct_items(items, records):
    # A recording imported twice can have different catalog IDs in older packs.
    seen = set()
    for index, item in enumerate(items):
        recording = records[("clips", item["clip_id"])].get("sha256") or item["clip_id"]
        if recording not in seen:
            seen.add(recording)
            yield index, item


def enter_lesson(state, role, experiment, records):
    items = experiment["onboarding_items"][role]
    dimension = role.removesuffix("_1d")
    demonstrations = []
    practice = []
    for index, item in distinct_items(items, records):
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
        state.update(stage="calibration_3d", correct=0)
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
        feedback = score_feedback(request.score, state.pop("trial")["reference_score"])
        state.update(stage="1d_feedback", correct=int(feedback["passed"]), feedback=feedback)
    elif request.action == "continue" and stage == "1d_feedback":
        feedback = state.pop("feedback")
        if feedback["passed"]:
            following = NEXT_STAGE[role]
            if following == "examples_intro":
                del state["remaining_practice"], state["dimension"]
                state.update(stage=following, correct=0)
            else:
                enter_lesson(state, following, experiment, records)
        else:
            next_practice(state, items, records)
    elif request.action == "restart" and stage == "1d_exhausted":
        enter_lesson(state, role, experiment, records)
    else:
        raise ValueError("Finish the current calibration step first")


def combined_step(state, request, experiment, records):
    items = experiment["onboarding_items"]["calibration_3d"]
    stage = state["stage"]
    if request.action == "begin" and stage == "calibration_3d":
        # Each pass keeps the canonical clip ID from the frozen pack, including across restarts.
        passed_clips = state.setdefault("passed_clips", [])
        practice = [index for index, item in distinct_items(items, records)
                    if item["clip_id"] not in passed_clips]
        random.SystemRandom().shuffle(practice)
        state["remaining_practice"] = practice
        next_practice(state, items, records)
    elif request.action == "answer" and stage == "3d_practice" and state["trial"]["playback"] == "ended":
        if request.scores is None:
            raise ValueError("Choose a score on each of the three SAM scales")
        trial = state.pop("trial")
        dimensions = {
            name: score_feedback(score, trial["reference_scores"][name])
            for name, score in request.scores.model_dump().items()
        }
        passed = sum(result["passed"] for result in dimensions.values()) >= 2
        if passed:
            state["passed_clips"].append(trial["clip_id"])
        state.update(stage="3d_feedback", correct=len(state["passed_clips"]),
                     combined_feedback={"passed": passed, "dimensions": dimensions})
    elif request.action == "continue" and stage == "3d_feedback":
        del state["combined_feedback"]
        if state["correct"] == 3:
            del state["passed_clips"], state["remaining_practice"]
            state["stage"] = "collection_intro"
        else:
            next_practice(state, items, records)
    elif request.action == "restart" and stage == "3d_exhausted":
        del state["remaining_practice"]
        state["stage"] = "calibration_3d"
    else:
        raise ValueError("Finish the current calibration step first")
