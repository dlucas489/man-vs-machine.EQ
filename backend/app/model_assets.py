"""Install model files without loading weights into RAM; reuse them offline at runtime."""

import hashlib
import json
import os
from pathlib import Path
from queue import Empty, Queue
import sys
import time
from threading import Thread
from urllib.request import urlopen

from .config import RUNTIME

MODELS = {
    "wav2vec2": {
        "repository": "audeering/wav2vec2-large-robust-12-ft-emotion-msp-dim",
        "order": ["arousal", "dominance", "valence"],
    },
    "wavlm": {
        "repository": "3loi/SER-Odyssey-Baseline-WavLM-Multi-Attributes",
        "order": ["arousal", "dominance", "valence"],
    },
    "whisper": {
        "repository": "tiantiaf/whisper-large-v3-msp-podcast-emotion-dim",
        "order": ["arousal", "valence", "dominance"],
    },
}
REPOSITORIES = {
    **{name: model["repository"] for name, model in MODELS.items()},
    "wavlm-backbone": "microsoft/wavlm-large",
    "whisper-backbone": "openai/whisper-large-v3",
    # The publisher's wrapper loads this processor before replacing it with large-v3.
    "whisper-processor": "openai/whisper-tiny",
}
VOX_REVISION = "85100e60844a3f324a139e24fb9225aa6d8e45d1"
VOX_SHA256 = "a1df8ce29fea464dc42bd93e6e1aeaa3951aac61dba33ba9a9af85466c538d71"
WRAPPER = RUNTIME / "vox-profile" / VOX_REVISION / "whisper_emotion_dim.py"
MANIFEST = RUNTIME / "models" / "manifest.json"
MANIFEST_VERSION = 1


def installed_assets():
    """Validate every expected file, without contacting the network or loading a model."""
    try:
        manifest = json.loads(MANIFEST.read_text())
        if manifest["version"] != MANIFEST_VERSION:
            raise ValueError("outdated model manifest")
        for name, repository in REPOSITORIES.items():
            asset = manifest["repositories"][name]
            if asset["repository"] != repository or not asset["revision"]:
                raise ValueError(f"incorrect repository for {name}")
            if not asset["files"]:
                raise ValueError(f"empty snapshot for {name}")
            for filename, size in asset["files"].items():
                path = Path(asset["path"]) / filename
                if not path.is_file() or path.stat().st_size != size:
                    raise ValueError(f"missing or incomplete file: {name}/{filename}")
        if hashlib.sha256(WRAPPER.read_bytes()).hexdigest() != VOX_SHA256:
            raise ValueError("missing or changed Whisper wrapper")
        return manifest
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(
            f"Model installation is incomplete ({error}). Run npm run install to repair it."
        ) from error


def selected_files(siblings, processor_only=False):
    """Select one PyTorch weight format, plus configs and publisher implementation code."""
    files = {file.rfilename: file for file in siblings}
    selected = {
        name for name in files
        if name.endswith((".json", ".py"))
        and "/" not in name
        and name != "training_args.json"
    }
    if processor_only:
        return [files["preprocessor_config.json"]]
    # Avoid downloading duplicate .bin, TensorFlow, ONNX, and Flax copies of the weights.
    if "model.safetensors" in files:
        selected.add("model.safetensors")
    elif "model.safetensors.index.json" in files:
        selected.update(name for name in files if name.endswith(".safetensors"))
    elif "pytorch_model.bin" in files:
        selected.add("pytorch_model.bin")
    elif "pytorch_model.bin.index.json" in files:
        selected.update(name for name in files if name.startswith("pytorch_model-") and name.endswith(".bin"))
    else:
        raise ValueError("Checkpoint contains no supported PyTorch weights")
    if "config.json" not in selected:
        raise ValueError("Checkpoint is missing config.json")
    return [files[name] for name in sorted(selected)]


def download_with_progress(download, partial, size, label):
    """Report real received bytes as clean lines, including in npm's piped output."""
    previous = -1
    last_report = 0.0
    print(f"[models] {label}: 0.0% downloading", flush=True)
    result = Queue()

    def transfer():
        try:
            result.put((True, download()))
        except BaseException as error:
            result.put((False, error))

    # A cancelled setup must not join a multi-gigabyte HTTP transfer. Daemon
    # workers stop with the process, leaving Hub's partial file available to resume.
    Thread(target=transfer, daemon=True).start()
    while True:
        try:
            succeeded, value = result.get(timeout=0.5)
        except Empty:
            try:
                received = min(partial.stat().st_size, size)
            except FileNotFoundError:
                received = 0
            now = time.monotonic()
            if received != previous and now - last_report >= 1:
                percent = min(99.9, 100 * received / size) if size else 0
                print(f"[models] {label}: {percent:.1f}% ({received / 1024**2:.1f}/{size / 1024**2:.1f} MiB)", flush=True)
                previous, last_report = received, now
            continue
        if not succeeded:
            raise value
        path = value
        break
    if Path(path).stat().st_size != size:
        raise ValueError(f"Incomplete download: {label}")
    print(f"[models] {label}: 100.0% downloaded", flush=True)
    return path


def install_assets():
    try:
        installed_assets()
        print("[models] All three models and their backbones are cached: 100% ready (no download needed).", flush=True)
        return
    except ValueError:
        pass
    # HTTP transfers support resumable downloads and avoid platform-specific Xet binaries.
    # We report byte progress ourselves so piped output stays readable and visible.
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "0"
    os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
    from huggingface_hub import HfApi, hf_hub_download, try_to_load_from_cache
    from huggingface_hub.constants import HF_HUB_CACHE
    from huggingface_hub.utils import disable_progress_bars

    disable_progress_bars()
    api = HfApi()
    print("[models] Resolving checkpoint revisions and download sizes…", flush=True)
    plans = []
    for name, repository in REPOSITORIES.items():
        info = api.model_info(repository, revision="main", files_metadata=True, timeout=30)
        files = selected_files(info.siblings, processor_only=name == "whisper-processor")
        if any(file.size is None for file in files):
            raise ValueError(f"Hub did not report download sizes for {repository}")
        plans.append((name, repository, info.sha, files))
    total = sum(file.size for _, _, _, files in plans for file in files)
    print(f"[models] {len(plans)} repositories, {total / 1024**3:.2f} GiB of model assets; existing cache files are reused.", flush=True)
    manifest = {"version": MANIFEST_VERSION, "repositories": {}}
    completed = 0
    for name, repository, revision, files in plans:
        print(f"[models] {name}: {repository} @ {revision[:12]}", flush=True)
        snapshot = None
        for file in files:
            cached = try_to_load_from_cache(repository, file.rfilename, revision=revision)
            cache_hit = isinstance(cached, str) and Path(cached).is_file() and Path(cached).stat().st_size == file.size
            if cache_hit:
                path = cached
                print(f"[models] {name}/{file.rfilename}: 100% cached", flush=True)
            else:
                print(f"[models] {name}/{file.rfilename}: downloading {file.size / 1024**2:.1f} MiB (byte progress below)", flush=True)
                # Hub's documented cache layout uses the LFS SHA-256 (or Git blob
                # SHA-1) as the partial filename. It is shared by resume/retry calls.
                blob = file.lfs.sha256 if file.lfs else file.blob_id
                partial = Path(HF_HUB_CACHE) / ("models--" + repository.replace("/", "--")) / "blobs" / (blob + ".incomplete")
                path = download_with_progress(
                    lambda: hf_hub_download(
                        repository, file.rfilename, revision=revision,
                        force_download=isinstance(cached, str),
                    ),
                    partial, file.size, f"{name}/{file.rfilename}",
                )
            # Hub returns snapshot paths rather than resolved blob paths; keep that layout.
            snapshot = str(Path(path).parent)
            completed += file.size
            print(f"[models] Overall {min(99.9, 100 * completed / total):.1f}% ({completed / 1024**3:.2f}/{total / 1024**3:.2f} GiB ready)", flush=True)
        manifest["repositories"][name] = {
            "repository": repository,
            "revision": revision,
            "path": snapshot,
            "files": {file.rfilename: file.size for file in files},
        }
    if not WRAPPER.is_file() or hashlib.sha256(WRAPPER.read_bytes()).hexdigest() != VOX_SHA256:
        print("[models] Downloading pinned Whisper implementation…", flush=True)
        url = f"https://raw.githubusercontent.com/tiantiaf0627/vox-profile-release/{VOX_REVISION}/src/model/emotion/whisper_emotion_dim.py"
        with urlopen(url, timeout=120) as response:
            content = response.read()
        if hashlib.sha256(content).hexdigest() != VOX_SHA256:
            raise ValueError("Whisper implementation checksum did not match the pinned source")
        WRAPPER.parent.mkdir(parents=True, exist_ok=True)
        temporary = WRAPPER.with_suffix(".tmp")
        temporary.write_bytes(content)
        temporary.replace(WRAPPER)
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    temporary = MANIFEST.with_suffix(".tmp")
    temporary.write_text(json.dumps(manifest, indent=2) + "\n")
    temporary.replace(MANIFEST)
    installed_assets()
    print("[models] 100% ready. Model files stay on disk until a prediction batch loads them.", flush=True)


if __name__ == "__main__":
    try:
        install_assets()
    except KeyboardInterrupt:
        print("\n[models] Installation interrupted. Downloads are preserved; rerun npm run install to resume.", file=sys.stderr, flush=True)
        sys.exit(130)
    except Exception as error:
        print(f"[models] Installation failed: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
        print("[models] Completed downloads are preserved. Fix the error and retry npm run install.", file=sys.stderr, flush=True)
        sys.exit(1)
