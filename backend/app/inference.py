"""Run scheduling and metadata; heavy model imports stay in the worker."""

import importlib.util
import os
import subprocess
import sys

from .config import ROOT, RUNTIME
from .model_assets import MODELS, installed_assets
from .storage import identifier, store, timestamp

PROCESSES = {}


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


def start_run(request):
    store.get("packs", request.pack_id)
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
            "status": "pending",
            "results": [],
            "errors": [],
            "checkpoints": {},
        }
        store.save("runs", run)
        log_path = RUNTIME / f"{run['id']}.log"
        with log_path.open("w") as log:
            process = subprocess.Popen(
                [sys.executable, "-m", "app.worker", run["id"]],
                cwd=ROOT,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        PROCESSES[run["id"]] = process
        run["pid"] = process.pid
        store.save("runs", run)
    return run


def get_run(run_id):
    run = store.get("runs", run_id)
    process = PROCESSES.get(run_id)
    if process is not None and process.poll() is not None:
        if run["status"] in ("pending", "running"):
            run.update(status="interrupted", finished_at=timestamp())
            run["errors"].append(
                {
                    "error": "The inference process stopped before completing. Start another batch to retry missing predictions."
                }
            )
            store.save("runs", run)
        PROCESSES.pop(run_id, None)
    elif process is None and run["status"] in ("pending", "running") and run.get("pid"):
        try:
            os.kill(run["pid"], 0)
        except ProcessLookupError:
            run.update(status="interrupted", finished_at=timestamp())
            store.save("runs", run)
    return run


def runs():
    return [get_run(run["id"]) for run in store.list("runs")]
