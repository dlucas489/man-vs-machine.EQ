"""Run scheduling and metadata; heavy model imports stay in the worker."""
import importlib.util
import os
import subprocess
import sys

from .config import ROOT, RUNTIME
from .storage import identifier, store, timestamp

MODELS = {
    "wav2vec2": {"repository": "audeering/wav2vec2-large-robust-12-ft-emotion-msp-dim", "order": ["arousal", "dominance", "valence"]},
    "wavlm": {"repository": "3loi/SER-Odyssey-Baseline-WavLM-Multi-Attributes", "order": ["arousal", "dominance", "valence"]},
    "whisper": {"repository": "tiantiaf/whisper-large-v3-msp-podcast-emotion-dim", "order": ["arousal", "valence", "dominance"]},
}


def model_status():
    ready = all(importlib.util.find_spec(name) is not None for name in ("torch", "transformers", "librosa", "loralib"))
    return {"installed": ready, "models": MODELS}


def start_run(request):
    store.get("packs", request.pack_id)
    if not model_status()["installed"]:
        raise ValueError('Install the optional model dependencies first: python -m pip install -e ".[models]"')
    with store.lock:
        for run in store.list("runs"):
            if run["status"] in ("pending", "running"):
                pid = run.get("pid")
                alive = False
                if pid:
                    try:
                        os.kill(pid, 0)
                        alive = True
                    except ProcessLookupError:
                        pass
                if alive:
                    raise ValueError("An inference batch is already running. Wait for it to finish.")
                run.update(status="interrupted", finished_at=timestamp())
                store.save("runs", run)
        run = {"id": identifier("run"), "created_at": timestamp(), **request.model_dump(),
               "models": list(dict.fromkeys(request.models)), "status": "pending", "results": [], "errors": [], "checkpoints": {}}
        store.save("runs", run)
        log_path = RUNTIME / f"{run['id']}.log"
        with log_path.open("w") as log:
            process = subprocess.Popen([sys.executable, "-m", "app.worker", run["id"]], cwd=ROOT,
                                       stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        run["pid"] = process.pid
        store.save("runs", run)
    return run
