"""Isolated, resumable inference batch: python -m app.worker RUN_ID."""

import gc
import hashlib
import importlib.metadata
import json
import math
import os
import sys
import time
from pathlib import Path

from . import adapters
from .config import DATA
from .model_assets import MODELS, installed_assets
from .inference import selected_predictions
from .storage import store, timestamp


def run_batch(run_id, registered=False):
    run = store.get("runs", run_id)
    if registered:
        for _ in range(100):
            if run.get("pid") == os.getpid() or run["status"] not in ("pending", "running"):
                break
            time.sleep(0.05)
            run = store.get("runs", run_id)
    with store.writing():
        records = store.records()
        run = records[("runs", run_id)]
        if registered and (run.get("pid") != os.getpid()
                           or run["status"] not in ("pending", "running")):
            return
        run.update(status="running", started_at=timestamp(), pid=os.getpid())
        store.persist(records)

    import torch

    assets = installed_assets()["repositories"]
    pack = store.get("packs", run["pack_id"])
    reusable = selected_predictions(pack, store.records()) if run.get("reuse_existing") else {}
    versions = {
        package: importlib.metadata.version(package)
        for package in (
            "torch",
            "transformers",
            "librosa",
            "huggingface-hub",
            "numpy",
            "loralib",
        )
    }
    implementation = hashlib.sha256(Path(adapters.__file__).read_bytes()).hexdigest()
    try:
        for name in run["models"]:
            predictor = None
            try:
                metadata = MODELS[name]
                asset = assets[name]
                revision = asset["revision"]
                configuration = {
                    "model": name,
                    "repository": metadata["repository"],
                    "revision": revision,
                    "preprocessing": adapters.PREPROCESSING,
                    "adapter_sha256": implementation,
                    "versions": versions,
                    "device": run["device"],
                    "output_order": metadata["order"],
                    "backbone_revisions": {
                        key: value["revision"]
                        for key, value in assets.items()
                        if key.startswith(name + "-")
                    },
                }
                if name == "whisper":
                    configuration["upstream_revision"] = adapters.VOX_REVISION
                fingerprint = hashlib.sha256(
                    json.dumps(configuration, sort_keys=True).encode()
                ).hexdigest()
                run["checkpoints"][name] = configuration
                store.save("runs", run)
                for item in pack["items"]:
                    clip = store.get("clips", item["clip_id"])
                    cached = reusable.get((clip["id"], name))
                    if cached:
                        run["results"].append({
                            "clip_id": clip["id"], "model": name,
                            "prediction_id": cached["id"], "cached": True,
                        })
                        store.save("runs", run)
                        continue
                    try:
                        actual_digest = hashlib.sha256(
                            (DATA / clip["file"]).read_bytes()
                        ).hexdigest()
                        if actual_digest != clip["sha256"]:
                            raise ValueError(
                                "Audio checksum changed since import; create a new pack from the intended files"
                            )
                    except Exception as error:
                        run["errors"].append(
                            {
                                "model": name,
                                "clip_id": clip["id"],
                                "error": f"{type(error).__name__}: {error}",
                            }
                        )
                        store.save("runs", run)
                        continue
                    prediction_id = (
                        "prediction-"
                        + hashlib.sha256(
                            (clip["sha256"] + fingerprint).encode()
                        ).hexdigest()[:32]
                    )
                    try:
                        store.get("predictions", prediction_id)
                        run["results"].append(
                            {
                                "clip_id": clip["id"],
                                "model": name,
                                "prediction_id": prediction_id,
                                "cached": True,
                            }
                        )
                        store.save("runs", run)
                        continue
                    except KeyError:
                        pass
                    try:
                        if predictor is None:
                            predictor = adapters.load_adapter(
                                name, asset["path"], revision, run["device"]
                            )
                        values = predictor(adapters.load_audio(DATA / clip["file"]))
                        if len(values) != 3 or not all(
                            math.isfinite(float(value)) for value in values
                        ):
                            raise ValueError(
                                "Model output must contain exactly three finite values"
                            )
                        raw = dict(zip(metadata["order"], map(float, values)))
                        store.save(
                            "predictions",
                            {
                                "id": prediction_id,
                                "clip_id": clip["id"],
                                "model": name,
                                "fingerprint": fingerprint,
                                "configuration": configuration,
                                "run_id": run_id,
                                "created_at": timestamp(),
                                "raw": raw,
                                "normalized": raw,
                                "outside_unit_interval": any(
                                    value < 0 or value > 1 for value in raw.values()
                                ),
                            },
                        )
                        run["results"].append(
                            {
                                "clip_id": clip["id"],
                                "model": name,
                                "prediction_id": prediction_id,
                                "cached": False,
                            }
                        )
                    except Exception as error:
                        run["errors"].append(
                            {
                                "model": name,
                                "clip_id": clip["id"],
                                "error": f"{type(error).__name__}: {error}",
                            }
                        )
                    store.save("runs", run)
            except Exception as error:
                run["errors"].append(
                    {"model": name, "error": f"{type(error).__name__}: {error}"}
                )
            finally:
                del predictor
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                if torch.backends.mps.is_available():
                    torch.mps.empty_cache()
        run["status"] = "completed_with_errors" if run["errors"] else "completed"
    except Exception as error:
        run["status"] = "failed"
        run["errors"].append({"error": f"{type(error).__name__}: {error}"})
    finally:
        run["finished_at"] = timestamp()
        store.save("runs", run)


if __name__ == "__main__":
    try:
        run_batch(sys.argv[1], registered="--registered" in sys.argv[2:])
    except Exception as error:
        failed = store.get("runs", sys.argv[1])
        failed.update(status="failed", finished_at=timestamp())
        failed["errors"].append({"error": f"{type(error).__name__}: {error}"})
        store.save("runs", failed)
        raise
