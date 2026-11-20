"""Experiment lifecycle and supervised participant collection."""

import math
import random
from datetime import datetime, timezone
from itertools import permutations

from . import calibration, onboarding
from .inference import selected_predictions
from .schemas import DEFAULT_INSTRUCTIONS, normalize
from .storage import identifier, store, timestamp

DIMENSIONS = ("valence", "arousal", "dominance")
QUESTION_ORDERS = list(permutations(DIMENSIONS))
OLD_SINGLE_PLAY_INSTRUCTIONS = (
    "Listen to each complete clip once. Rate the emotion expressed by the speaker on all three scales, then continue."
)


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


def onboarding_items(selections, records):
    """Snapshot each assigned pool in the order the researcher selected."""
    pools = {}
    for role, pack_id in selections.items():
        pack = records[("packs", pack_id)]
        items = [dict(item) for item in pack["items"]]
        if role in ("sound_check", "speech_check"):
            labels = []
            for item in items:
                if isinstance(item.get("contains_beep"), bool):
                    label = "tone" if item["contains_beep"] else "silence"
                elif role == "speech_check" and item.get("reference_id"):
                    label = "speech"
                else:
                    raise ValueError(f'{pack["name"]} has a clip without a listening-check answer key')
                item["audio_type"] = label
                labels.append(label)
            if role == "sound_check" and (
                len(items) < 5 or min(labels.count("tone"), labels.count("silence")) < 2
            ):
                raise ValueError("Sound Check needs five trials including at least two tones and two silences")
            if role == "speech_check" and set(labels) != {"tone", "silence", "speech"}:
                raise ValueError("Speech Check needs tone, silence, and speech trials")
        else:
            minimum = {"examples": 1, "calibration_3d": 3}.get(role, 2)
            if len(items) < minimum:
                raise ValueError(f'{pack["name"]} needs at least {minimum} clips for this role')
            # Keep one practice clip when using an older two-clip teaching pack.
            demo_count = min(2, len(items) - 1)
            for index, item in enumerate(items):
                reference = records.get(("reference", item.get("reference_id")))
                if not reference or reference["clip_id"] != item["clip_id"]:
                    raise ValueError(f'{pack["name"]} needs a human reference for each clip')
                if role.endswith("_1d"):
                    item["purpose"] = "demo" if index < demo_count else "practice"
        pools[role] = items
    return pools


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
        protocol = request.model_dump(exclude_none=True)
        if request.onboarding_packs:
            scale = {"minimum": 1.0, "maximum": 5.0, "step": 0.5}
            if "scale" in request.model_fields_set and protocol["scale"] != scale:
                raise ValueError("Enriched experiments use the 1–5 scale in half-point steps")
            protocol["scale"] = scale
            protocol["input_order"] = "random"
            protocol["onboarding_items"] = onboarding_items(protocol["onboarding_packs"], records)
        experiment = {
            "id": identifier("experiment"), "created_at": timestamp(),
            **protocol, "name": name, "status": "open",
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
        order = [item["clip_id"] for item in experiment.get("comparison_items", pack["items"])]
        if experiment["order"] == "random":
            random.SystemRandom().shuffle(order)
        session = {
            "id": identifier("session"), "created_at": timestamp(),
            "experiment_id": experiment["id"], "participant": participant,
            **request.model_dump(include={"age", "sex"}, exclude_none=True),
            "order": order,
            "position": 0, "playback": {}, "completed_at": None,
        }
        if experiment.get("onboarding_packs"):
            pools = experiment["onboarding_items"]
            if len(list(calibration.distinct_items(pools["calibration_3d"], records))) < 3:
                raise ValueError(
                    "This experiment needs three distinct recordings for combined calibration. "
                    "Open a new experiment with a calibration pack that contains at least three."
                )
            session["onboarding"] = onboarding.welcome(pools)
        else:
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
            session["dimension_order"] = dimension_order
        records[("sessions", session["id"])] = session
        store.persist(records)
        return session_view(session["id"], records)


def trial_dimension_order(session, position):
    if "dimension_orders" in session and position < len(session["order"]):
        return session["dimension_orders"][position]
    return session.get("dimension_order", list(DIMENSIONS))


def session_view(session_id, records=None):
    records = store.records() if records is None else records
    session = records[("sessions", session_id)]
    experiment = records[("experiments", session["experiment_id"])]
    position = session["position"]
    if position >= len(session["order"]) and not completed_session(session, records):
        raise ValueError("This participant attempt is incomplete. Discard it and start again.")
    clip = None
    if "onboarding" not in session and position < len(session["order"]):
        asset = records[("clips", session["order"][position])]
        playback = session["playback"].get(str(position), {"plays": 0, "ended": False})
        clip = {"id": asset["id"], "duration": asset["duration"], "playback": playback}
    protocol = {key: experiment[key] for key in (
        "id", "name", "instructions", "scale", "order", "max_plays"
    )}
    protocol["has_onboarding"] = bool(experiment.get("onboarding_packs"))
    if (protocol["has_onboarding"] and protocol["max_plays"] > 1
            and protocol["instructions"] == OLD_SINGLE_PLAY_INSTRUCTIONS):
        protocol["instructions"] = DEFAULT_INSTRUCTIONS
    return {
        key: session[key]
        for key in ("id", "participant", "position", "completed_at")
    } | {
        "total": len(session["order"]), "clip": clip,
        **({"onboarding": onboarding.participant_view(session)} if "onboarding" in session else {}),
        "dimension_order": trial_dimension_order(session, position),
        # Participant responses contain only the protocol, never reference/model scores.
        "experiment": protocol,
    }


def update_onboarding(session_id, request):
    with store.writing():
        records = store.records()
        session = records[("sessions", session_id)]
        experiment = records[("experiments", session["experiment_id"])]
        if request.action == "begin" and request.version == session.get("collection_begin_version"):
            return session_view(session_id, records)
        if experiment.get("status") != "open" or "onboarding" not in session:
            raise ValueError("This session is not in onboarding")
        state = session["onboarding"]
        onboarding.apply_action(state, request, experiment, records)
        if state["stage"] == "collection":
            rng = random.SystemRandom()
            session["dimension_orders"] = [list(rng.choice(QUESTION_ORDERS)) for _ in session["order"]]
            session["collection_begin_version"] = request.version
            del session["onboarding"]
        store.persist(records)
        return session_view(session_id, records)


def onboarding_audio(session_id, trial_id):
    records = store.records()
    session = records[("sessions", session_id)]
    state = session.get("onboarding", {})
    trials = state.get("demonstrations", []) if "trial" not in state else [state["trial"]]
    for trial in trials:
        if trial["id"] == trial_id:
            return store.data / records[("clips", trial["clip_id"])]["file"]
    raise KeyError("This listening trial is no longer current")


def current_trial(records, session_id, position):
    session = records[("sessions", session_id)]
    experiment = records[("experiments", session["experiment_id"])]
    if experiment.get("status") != "open":
        raise ValueError("This experiment is closed")
    if "onboarding" in session:
        raise ValueError("Complete participant onboarding before beginning collection")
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
            "dimension_order": trial_dimension_order(session, request.position),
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
