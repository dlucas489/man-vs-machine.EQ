# run scheduling. heavy model imports stay in the worker

import importlib.util
import math
import os
import subprocess
import sys

from .config import ROOT, RUNTIME
from .model_assets import MODELS, installed_assets
from .storage import identifier, store, timestamp

PROCESSES = {}


def selected_predictions(pack, records):
    """Reuse the latest saved finite triplet for each recording and model."""
    clip_ids = {item["clip_id"] for item in pack["items"]}
    selected = {}
    for (kind, _), record in records.items():
        if kind != "predictions" or record["clip_id"] not in clip_ids or record["model"] not in MODELS:
            continue
        scores = record.get("normalized", {})
        if not all(isinstance(scores.get(dimension), (int, float))
                   and math.isfinite(scores[dimension])
                   for dimension in ("valence", "arousal", "dominance")):
            continue
        key = (record["clip_id"], record["model"])
        previous = selected.get(key)
        if previous is None or (record["created_at"], record["id"]) > (
                previous["created_at"], previous["id"]):
            selected[key] = record
    return selected


def preparation(pack, records=None):
    if pack.get("non_speech"):
        return {"status": "skipped", "completed": 0, "total": 0}
    records = store.records() if records is None else records
    completed = len(selected_predictions(pack, records))
    total = len(pack["items"]) * len(MODELS)
    result = {"status": "unprepared", "completed": completed, "total": total}
    batches = sorted(
        (record for (kind, _), record in records.items()
         if kind == "runs" and record["pack_id"] == pack["id"]),
        key=lambda record: (record["created_at"], record["id"]),
    )
    latest = batches[-1] if batches else None
    if latest:
        result["run_id"] = latest["id"]
    if completed == total and total:
        result["status"] = "ready"
    elif latest and latest["status"] in ("pending", "running"):
        result["status"] = "processing"
    elif pack.get("preparation_error"):
        result.update(status="failed", error=pack["preparation_error"])
    elif latest:
        errors = list(dict.fromkeys(item["error"] for item in latest.get("errors", [])))
        result.update(status="failed", error="; ".join(errors) or
                      "Some model scores are missing. Retry preparing this pack.")
    return result


def pack_view(pack, records=None):
    records = store.records() if records is None else records
    items = [
        {**item, "sha256": records[("clips", item["clip_id"])].get("sha256")}
        for item in pack["items"]
    ]
    return {**pack, "items": items, "preparation": preparation(pack, records)}


def prepare_pack(pack_id):
    from .schemas import RunInput

    pack = store.get("packs", pack_id)
    if pack.get("non_speech"):
        return pack_view(pack)
    # Refresh process status, but an already-ready pack needs no model installation.
    runs()
    status = preparation(pack)
    if status["status"] in ("ready", "processing"):
        return pack_view(pack)
    if "preparation_error" in pack:
        del pack["preparation_error"]
        store.save("packs", pack)
    try:
        start_run(RunInput(pack_id=pack_id), reuse_existing=True)
    except Exception as error:
        pack["preparation_error"] = str(error)
        store.save("packs", pack)
    return pack_view(pack)


def model_status():
    ready = all(
        importlib.util.find_spec(name) is not None
        for name in ("torch", "transformers", "librosa", "loralib")
    )
    try:
        installed_assets()
    except ValueError:
        ready = False
    return {"installed": ready, "models": MODELS}


def start_run(request, reuse_existing=False):
    if store.get("packs", request.pack_id).get("non_speech"):
        raise ValueError("Model preparation is bypassed for this Audio Pack")
    if not model_status()["installed"]:
        raise ValueError(
            "Model installation is incomplete. Run npm run install, then restart the app."
        )
    with store.lock:
        for run in runs():
            if run["status"] in ("pending", "running"):
                pid = run.get("pid")
                alive = False
                process = PROCESSES.get(run["id"])
                if process is not None and process.poll() is not None:
                    pid = None
                if pid:
                    try:
                        os.kill(pid, 0)
                        alive = True
                    except ProcessLookupError:
                        pass
                if alive:
                    raise ValueError(
                        "An inference batch is already running. Wait for it to finish."
                    )
                run.update(status="interrupted", finished_at=timestamp())
                store.save("runs", run)
        run = {
            "id": identifier("run"),
            "created_at": timestamp(),
            **request.model_dump(),
            "models": list(dict.fromkeys(request.models)),
            "reuse_existing": reuse_existing,
            "status": "pending",
            "results": [],
            "errors": [],
            "checkpoints": {},
        }
        store.save("runs", run)
        log_path = RUNTIME / f"{run['id']}.log"
        try:
            with log_path.open("w") as log:
                process = subprocess.Popen(
                    [sys.executable, "-m", "app.worker", run["id"], "--registered"],
                    cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            PROCESSES[run["id"]] = process
            run["pid"] = process.pid
        except OSError as error:
            run.update(status="failed", finished_at=timestamp())
            run["errors"].append({"error": str(error)})
        store.save("runs", run)
    return run


def get_run(run_id):
    # A launch holds this lock until its PID is saved; readers cannot mistake it for an orphan.
    with store.lock:
        run = store.get("runs", run_id)
        process = PROCESSES.get(run_id)
        interrupted = False
        if process is not None and process.poll() is not None:
            interrupted = True
            PROCESSES.pop(run_id, None)
        elif process is None and run["status"] in ("pending", "running"):
            if not run.get("pid"):
                interrupted = True
            else:
                try:
                    os.kill(run["pid"], 0)
                except ProcessLookupError:
                    interrupted = True
        if interrupted and run["status"] in ("pending", "running"):
            run.update(status="interrupted", finished_at=timestamp())
            run["errors"].append({
                "error": "The inference process stopped before completing. Retry preparing this pack."
            })
            store.save("runs", run)
        return run


def runs():
    return [get_run(run["id"]) for run in store.list("runs")]
