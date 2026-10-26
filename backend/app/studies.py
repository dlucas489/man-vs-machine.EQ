"""Current study settings, assigned orders, playback state, and participant ratings."""

import math
import random
from datetime import datetime, timezone

from .schemas import normalize
from .storage import identifier, store, timestamp


def create_experiment(request):
    store.get("packs", request.pack_id)
    existing = store.list("experiments")
    current = (
        max(existing, key=lambda item: item["created_at"])
        if existing
        else {
            "id": identifier("experiment"),
            "created_at": timestamp(),
        }
    )
    return store.save("experiments", {**current, **request.model_dump()})


def create_session(request):
    experiment = store.get("experiments", request.experiment_id)
    pack = store.get("packs", experiment["pack_id"])
    order = [item["clip_id"] for item in pack["items"]]
    if experiment["order"] == "random":
        random.SystemRandom().shuffle(order)
    session = {
        "id": identifier("session"),
        "created_at": timestamp(),
        **request.model_dump(),
        "order": order,
        "position": 0,
        "playback": {},
        "completed_at": None,
    }
    store.save("sessions", session)
    return session_view(session["id"])


def session_view(session_id):
    session = store.get("sessions", session_id)
    experiment = store.get("experiments", session["experiment_id"])
    position = session["position"]
    clip = None
    if position < len(session["order"]):
        asset = store.get("clips", session["order"][position])
        playback = session["playback"].get(str(position), {"plays": 0, "ended": False})
        clip = {"id": asset["id"], "duration": asset["duration"], "playback": playback}
    # References and predictions are deliberately absent from participant responses.
    return {
        key: session[key]
        for key in ("id", "participant", "sandbox", "position", "completed_at")
    } | {"total": len(session["order"]), "experiment": experiment, "clip": clip}


def current_trial(session_id, position):
    session = store.get("sessions", session_id)
    if position != session["position"] or position >= len(session["order"]):
        raise ValueError("This trial is no longer current. Refresh the session.")
    return session, store.get("experiments", session["experiment_id"])


def start_playback(session_id, position):
    with store.lock:
        session, experiment = current_trial(session_id, position)
        key = str(position)
        playback = session["playback"].get(key, {"plays": 0, "ended": False})
        if playback["plays"] >= experiment["max_plays"]:
            raise ValueError("The playback limit has been reached")
        session["playback"][key] = {
            "plays": playback["plays"] + 1,
            "started_at": timestamp(),
            "ended": False,
        }
        store.save("sessions", session)
    return session_view(session_id)


def finish_playback(session_id, position):
    with store.lock:
        session, _ = current_trial(session_id, position)
        playback = session["playback"].get(str(position))
        if not playback:
            raise ValueError("Start playback first")
        clip = store.get("clips", session["order"][position])
        elapsed = (
            datetime.now(timezone.utc) - datetime.fromisoformat(playback["started_at"])
        ).total_seconds()
        if elapsed < max(0, clip["duration"] - 0.5):
            raise ValueError("Listen to the complete clip before rating")
        playback["ended"] = True
        playback["ended_at"] = timestamp()
        store.save("sessions", session)
    return session_view(session_id)


def submit_rating(session_id, request):
    with store.lock:
        session = store.get("sessions", session_id)
        rating_id = f"{session_id}-{request.position}"
        try:
            existing = store.get("participants", rating_id)
        except KeyError:
            existing = None
        if existing:
            if existing["raw"] != request.values.model_dump():
                raise ValueError("Submitted ratings cannot be modified")
            # Recover safely if the process stopped after saving the rating.
            if session["position"] == request.position:
                advance(session)
            return session_view(session_id)
        session, experiment = current_trial(session_id, request.position)
        playback = session["playback"].get(str(request.position), {})
        if not playback.get("ended"):
            raise ValueError("Listen to the complete clip before submitting")
        raw = request.values.model_dump()
        normalized = normalize(raw, experiment["scale"])
        for value in raw.values():
            steps = (value - experiment["scale"]["minimum"]) / experiment["scale"][
                "step"
            ]
            if not math.isclose(steps, round(steps), abs_tol=1e-7):
                raise ValueError("Choose one of the configured scale values")
        store.save(
            "participants",
            {
                "id": rating_id,
                "session_id": session_id,
                "experiment_id": experiment["id"],
                "participant": session["participant"],
                "sandbox": session["sandbox"],
                "clip_id": session["order"][request.position],
                "position": request.position,
                "raw": raw,
                "normalized": normalized,
                "scale": experiment["scale"],
                "created_at": timestamp(),
            },
        )
        advance(session)
        return session_view(session_id)


def advance(session):
    session["position"] += 1
    if session["position"] == len(session["order"]):
        session["completed_at"] = timestamp()
    store.save("sessions", session)


def clear_sandbox():
    with store.lock:
        for rating in store.list("participants"):
            if rating["sandbox"]:
                store.delete("participants", rating["id"])
        for session in store.list("sessions"):
            if session["sandbox"]:
                store.delete("sessions", session["id"])
    return {"message": "Sandbox sessions and ratings cleared"}
