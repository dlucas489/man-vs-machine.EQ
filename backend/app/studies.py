"""Experiment lifecycle and supervised participant collection."""

import math
import random
from datetime import datetime, timezone
from itertools import permutations

from .inference import selected_predictions
from .schemas import normalize
from .storage import identifier, store, timestamp

DIMENSIONS = ("valence", "arousal", "dominance")
QUESTION_ORDERS = list(permutations(DIMENSIONS))


def experiment_items(pack, records):
    predictions = selected_predictions(pack, records)
    return [
        {**item, "prediction_ids": {
            model: prediction["id"]
            for (clip_id, model), prediction in predictions.items()
            if clip_id == item["clip_id"]
        }}
        for item in pack["items"]
    ]


def completed_session(session, records):
    """A completion marker is valid only with every expected durable response."""
    if not session.get("completed_at") or session["position"] != len(session["order"]):
        return False
    for position, clip_id in enumerate(session["order"]):
        rating = records.get(("participants", f"{session['id']}-{position}"))
        if not rating or (rating["session_id"], rating["position"], rating["clip_id"]) != (
                session["id"], position, clip_id):
            return False
    return True


def remove_sessions(records, session_ids):
    if not session_ids:
        return
    # Remove responses first; interrupted cleanup must not leave orphaned ratings.
    for key, record in list(records.items()):
        if key[0] == "participants" and record["session_id"] in session_ids:
            del records[key]
    store.persist(records)
    for session_id in session_ids:
        records.pop(("sessions", session_id), None)


def initialize():
    """Close legacy configurations and discard attempts interrupted by a restart."""
    with store.writing():
        records = store.records()
        for (kind, _), experiment in records.items():
            if kind == "experiments" and "status" not in experiment:
                pack = records[("packs", experiment["pack_id"])]
                experiment.update(
                    status="closed", closed_at=timestamp(),
                    comparison_items=experiment_items(pack, records),
                )
        unfinished = {
            record["id"] for (kind, _), record in records.items()
            if kind == "sessions" and not completed_session(record, records)
        }
        remove_sessions(records, unfinished)
        store.persist(records)


def create_experiment(request):
    with store.writing():
        records = store.records()
        if any(kind == "experiments" and value.get("status") == "open"
               for (kind, _), value in records.items()):
            raise ValueError("Close the open experiment before opening another")
        pack = records[("packs", request.pack_id)]
        if pack.get("non_speech"):
            raise ValueError("Choose a prepared speech Audio Pack for the experiment")
        items = experiment_items(pack, records)
        if not items or any(len(item["prediction_ids"]) != 3 for item in items):
            raise ValueError("The Audio Pack needs all three model scores for every clip")
        name = request.name.strip()
        if not name:
            raise ValueError("Enter an experiment name")
        experiment = {
            "id": identifier("experiment"), "created_at": timestamp(),
            **request.model_dump(), "name": name, "status": "open",
            "closed_at": None, "comparison_items": items,
        }
        records[("experiments", experiment["id"])] = experiment
        store.persist(records)
    return experiment


def close_experiment(experiment_id):
    with store.writing():
        records = store.records()
        experiment = records[("experiments", experiment_id)]
        if any(kind == "sessions" and value["experiment_id"] == experiment_id
               and not completed_session(value, records)
               for (kind, _), value in records.items()):
            raise ValueError("Finish or discard the current participant before closing")
        if experiment.get("status") != "closed":
            experiment.update(status="closed", closed_at=timestamp())
            store.persist(records)
    return experiment


def rename_experiment(experiment_id, name):
    name = name.strip()
    if not 1 <= len(name) <= 200:
        raise ValueError("Experiment names must contain between 1 and 200 characters")
    with store.writing():
        records = store.records()
        experiment = records[("experiments", experiment_id)]
        experiment["name"] = name
        store.persist(records)
    return experiment


def reopen_experiment(experiment_id):
    with store.writing():
        records = store.records()
        experiment = records[("experiments", experiment_id)]
        if any(kind == "experiments" and value["id"] != experiment_id
               and value.get("status") == "open"
               for (kind, _), value in records.items()):
            raise ValueError("Close the open experiment before reopening another")
        if experiment.get("status") != "open":
            experiment.update(status="open", closed_at=None)
            store.persist(records)
    return experiment


def delete_experiment(experiment_id):
    with store.writing():
        records = store.records()
        records[("experiments", experiment_id)]
        session_ids = {
            value["id"] for (kind, _), value in records.items()
            if kind == "sessions" and value["experiment_id"] == experiment_id
        }
        # Persist dependent removals before their parent, so an interrupted write
        # cannot leave a rating or session pointing to a missing experiment.
        remove_sessions(records, session_ids)
        store.persist(records)
        del records[("experiments", experiment_id)]
        store.persist(records)
    return {"deleted": experiment_id}


def create_session(request):
    with store.writing():
        records = store.records()
        experiment = records[("experiments", request.experiment_id)]
        if experiment.get("status") != "open":
            raise ValueError("Open an experiment before collecting participant ratings")
        if any(kind == "sessions" and not completed_session(value, records)
               for (kind, _), value in records.items()):
            raise ValueError("Finish or discard the current participant first")
        participant = request.participant.strip()
        if not participant:
            raise ValueError("Enter a participant name")
        pack = records[("packs", experiment["pack_id"])]
        order = [item["clip_id"] for item in pack["items"]]
        if experiment["order"] == "random":
            random.SystemRandom().shuffle(order)
        dimension_order = list(DIMENSIONS)
        if experiment.get("input_order") == "random":
            random.SystemRandom().shuffle(dimension_order)
        elif "input_order" not in experiment:
            # Saved protocols retain their original counterbalancing behavior.
            completed = sum(
                kind == "sessions" and value["experiment_id"] == experiment["id"]
                and completed_session(value, records)
                for (kind, _), value in records.items()
            )
            dimension_order = list(QUESTION_ORDERS[completed % len(QUESTION_ORDERS)])
        session = {
            "id": identifier("session"), "created_at": timestamp(),
            "experiment_id": experiment["id"], "participant": participant,
            **request.model_dump(include={"age", "sex"}, exclude_none=True),
            "order": order, "dimension_order": dimension_order,
            "position": 0, "playback": {}, "completed_at": None,
        }
        records[("sessions", session["id"])] = session
        store.persist(records)
        return session_view(session["id"], records)


def session_view(session_id, records=None):
    records = store.records() if records is None else records
    session = records[("sessions", session_id)]
    experiment = records[("experiments", session["experiment_id"])]
    position = session["position"]
    if position >= len(session["order"]) and not completed_session(session, records):
        raise ValueError("This participant attempt is incomplete. Discard it and start again.")
    clip = None
    if position < len(session["order"]):
        asset = records[("clips", session["order"][position])]
        playback = session["playback"].get(str(position), {"plays": 0, "ended": False})
        clip = {"id": asset["id"], "duration": asset["duration"], "playback": playback}
    return {
        key: session[key]
        for key in ("id", "participant", "position", "completed_at")
    } | {
        "total": len(session["order"]), "clip": clip,
        "dimension_order": session.get("dimension_order", list(DIMENSIONS)),
        # Participant responses contain only the protocol, never reference/model scores.
        "experiment": {key: experiment[key] for key in (
            "id", "name", "instructions", "scale", "order", "max_plays"
        )},
    }


def current_trial(records, session_id, position):
    session = records[("sessions", session_id)]
    experiment = records[("experiments", session["experiment_id"])]
    if experiment.get("status") != "open":
        raise ValueError("This experiment is closed")
    if position != session["position"] or position >= len(session["order"]):
        raise ValueError("This trial is no longer current")
    return session, experiment


def start_playback(session_id, position):
    with store.writing():
        records = store.records()
        session, experiment = current_trial(records, session_id, position)
        key = str(position)
        playback = session["playback"].get(key, {"plays": 0, "ended": False})
        if playback["plays"] >= experiment["max_plays"]:
            raise ValueError("The playback limit has been reached")
        if playback["plays"] and not playback["ended"]:
            raise ValueError("Finish the current listen before playing again")
        session["playback"][key] = {
            "plays": playback["plays"] + 1,
            "started_at": timestamp(), "ended": False,
        }
        store.persist(records)
        return session_view(session_id, records)


def finish_playback(session_id, position):
    with store.writing():
        records = store.records()
        session, _ = current_trial(records, session_id, position)
        playback = session["playback"].get(str(position))
        if not playback:
            raise ValueError("Start playback first")
        clip = records[("clips", session["order"][position])]
        elapsed = (
            datetime.now(timezone.utc) - datetime.fromisoformat(playback["started_at"])
        ).total_seconds()
        if elapsed < max(0, clip["duration"] - 0.5):
            raise ValueError("Listen to the complete clip before rating")
        playback.update(ended=True, ended_at=timestamp())
        store.persist(records)
        return session_view(session_id, records)


def submit_rating(session_id, request):
    with store.writing():
        records = store.records()
        session = records[("sessions", session_id)]
        rating_id = f"{session_id}-{request.position}"
        existing = records.get(("participants", rating_id))
        if existing:
            if existing["raw"] != request.values.model_dump():
                raise ValueError("Submitted ratings cannot be modified")
            if session["position"] == request.position:
                advance(session)
                store.persist(records)
            return session_view(session_id, records)
        session, experiment = current_trial(records, session_id, request.position)
        playback = session["playback"].get(str(request.position), {})
        if not playback.get("ended"):
            raise ValueError("Listen to the complete clip before submitting")
        raw = request.values.model_dump()
        normalized = normalize(raw, experiment["scale"])
        for value in raw.values():
            steps = (value - experiment["scale"]["minimum"]) / experiment["scale"]["step"]
            if not math.isclose(steps, round(steps), abs_tol=1e-7):
                raise ValueError("Choose one of the configured scale values")
        records[("participants", rating_id)] = {
            "id": rating_id, "session_id": session_id,
            "experiment_id": experiment["id"], "participant": session["participant"],
            "clip_id": session["order"][request.position], "position": request.position,
            "raw": raw, "normalized": normalized, "scale": experiment["scale"],
            "created_at": timestamp(),
        }
        # Persist the response before publishing progress/completion in its separate CSV.
        store.persist(records)
        advance(session)
        store.persist(records)
        return session_view(session_id, records)


def advance(session):
    session["position"] += 1
    if session["position"] == len(session["order"]):
        session["completed_at"] = timestamp()


def discard_session(session_id):
    with store.writing():
        records = store.records()
        session = records.get(("sessions", session_id))
        if session and completed_session(session, records):
            raise ValueError("Completed participant ratings cannot be discarded")
        remove_sessions(records, {session_id})
        store.persist(records)
    return {"message": "Participant attempt discarded", "session_id": session_id}


def clear_sandbox():
    # Kept only for reading/maintaining older workspaces; no longer exposed in the UI.
    store.clear_sandbox()
    return {"message": "Sandbox sessions and ratings cleared"}
