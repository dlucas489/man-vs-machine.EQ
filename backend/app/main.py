from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from . import analysis, catalog, inference, studies
from .config import DATA, ROOT
from .onboarding import OnboardingAction, SAMPLE_TRIALS
from .schemas import (
    ExperimentInput,
    NameInput,
    PackImport,
    PackSelection,
    RatingInput,
    RunInput,
    SessionInput,
    TrialInput,
)
from .storage import identifier, store


@asynccontextmanager
async def lifespan(app):
    store.rebuild()
    studies.initialize()
    yield


app = FastAPI(title="Speech emotion study", version="0.1.0", lifespan=lifespan)


@app.exception_handler(ValueError)
def invalid_input(request: Request, error: ValueError):
    return JSONResponse(status_code=400, content={"detail": str(error)})


@app.exception_handler(KeyError)
def missing_record(request: Request, error: KeyError):
    return JSONResponse(status_code=404, content={"detail": str(error)})


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/catalog")
def list_catalog():
    batches = inference.runs()
    records = store.records()

    def category(name):
        return sorted((record for (kind, _), record in records.items() if kind == name),
                      key=lambda record: (record.get("created_at", ""), record["id"]))

    return {
        "packs": [inference.pack_view(pack, records) for pack in category("packs")],
        "experiments": category("experiments"),
        "sessions": category("sessions"),
        "runs": batches,
        "inference": inference.model_status(),
    }


@app.post("/api/packs/import")
def import_pack(request: PackImport):
    # Download and audio errors should be actionable in the researcher interface.
    try:
        pack = catalog.import_pack(request)
        return inference.prepare_pack(pack["id"])
    except (ValueError, KeyError):
        raise
    except Exception as error:
        raise ValueError(
            f"Import failed ({type(error).__name__}). Check the source, access, and CSV paths. No pack was published."
        ) from error


@app.post("/api/packs/selection")
def select_pack(request: PackSelection):
    pack = catalog.select_pack(request)
    return inference.prepare_pack(pack["id"])


@app.get("/api/packs/{pack_id}")
def pack_detail(pack_id: str):
    return inference.pack_view(catalog.pack_detail(pack_id))


@app.patch("/api/packs/{pack_id}")
def rename_pack(pack_id: str, request: NameInput):
    return catalog.rename_pack(pack_id, request.name)


@app.post("/api/packs/{pack_id}/prepare")
def prepare_pack(pack_id: str):
    return inference.prepare_pack(pack_id)


@app.delete("/api/packs/{pack_id}")
def delete_pack(pack_id: str):
    return catalog.delete_pack(pack_id)


@app.post("/api/experiments")
def create_experiment(request: ExperimentInput):
    return studies.create_experiment(request)


@app.patch("/api/experiments/{experiment_id}")
def rename_experiment(experiment_id: str, request: NameInput):
    return studies.rename_experiment(experiment_id, request.name)


@app.post("/api/experiments/{experiment_id}/close")
def close_experiment(experiment_id: str):
    return studies.close_experiment(experiment_id)


@app.post("/api/experiments/{experiment_id}/reopen")
def reopen_experiment(experiment_id: str):
    return studies.reopen_experiment(experiment_id)


@app.delete("/api/experiments/{experiment_id}")
def delete_experiment(experiment_id: str):
    return studies.delete_experiment(experiment_id)


@app.post("/api/sessions")
def create_session(request: SessionInput):
    return studies.create_session(request)


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str):
    return studies.session_view(session_id)


@app.get("/api/sound-check/sample/{number}")
def sound_check_sample(number: str):
    if number not in SAMPLE_TRIALS:
        raise KeyError("Unknown sample")
    sample = ROOT / "data" / "audio" / "beeps-and-nonbeeps" / f"trial_{number}.wav"
    return FileResponse(sample, media_type="audio/wav")


@app.get("/api/sessions/{session_id}/onboarding/audio/{trial_id}")
def onboarding_audio(session_id: str, trial_id: str):
    return FileResponse(studies.onboarding_audio(session_id, trial_id))


@app.post("/api/sessions/{session_id}/onboarding")
def update_onboarding(session_id: str, request: OnboardingAction):
    return studies.update_onboarding(session_id, request)


@app.post("/api/sessions/{session_id}/play")
def play(session_id: str, request: TrialInput):
    return studies.start_playback(session_id, request.position)


@app.post("/api/sessions/{session_id}/ended")
def ended(session_id: str, request: TrialInput):
    return studies.finish_playback(session_id, request.position)


@app.post("/api/sessions/{session_id}/ratings")
def rate(session_id: str, request: RatingInput):
    return studies.submit_rating(session_id, request)


@app.post("/api/sessions/{session_id}/discard")
def discard_session(session_id: str):
    return studies.discard_session(session_id)


@app.get("/api/audio/{clip_id}")
def audio(clip_id: str):
    clip = store.get("clips", clip_id)
    return FileResponse(DATA / clip["file"])


@app.patch("/api/audio/{clip_id}")
def rename_audio(clip_id: str, request: NameInput):
    return catalog.rename_audio(clip_id, request.name)


@app.get("/api/data/master")
def master_csv():
    store.rebuild()
    return FileResponse(store.master, filename="master.csv")


@app.get("/api/data/clips/{clip_id}")
def clip_csv(clip_id: str):
    store.get("clips", clip_id)
    return FileResponse(store.details / f"{clip_id}.csv", filename=f"{clip_id}.csv")


@app.get("/api/analysis/{experiment_id}")
def comparisons(
    experiment_id: str,
    include_sandbox: bool = False,
    kind: str = "",
    rater: str = "",
    clip_id: str = "",
):
    return analysis.comparison(experiment_id, include_sandbox, kind, rater, clip_id)


@app.post("/api/analysis/{experiment_id}/export")
def export(
    experiment_id: str,
    include_sandbox: bool = False,
    kind: str = "",
    rater: str = "",
    clip_id: str = "",
):
    return analysis.export_analysis(
        experiment_id, include_sandbox, kind, rater, clip_id
    )


@app.post("/api/runs")
def start_run(request: RunInput):
    return inference.start_run(request)


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    return inference.get_run(run_id)


@app.post("/api/snapshot")
def snapshot():
    relative = Path("experiments") / "snapshots" / f"{identifier('snapshot')}.zip"
    destination = DATA / relative
    store.snapshot(destination)
    return {"files": [relative.as_posix()]}


@app.get("/api/files/{relative:path}")
def download_export(relative: str):
    path = (DATA / relative).resolve()
    if not path.is_relative_to(
        DATA / "experiments" / "exports"
    ) and not path.is_relative_to(DATA / "experiments" / "snapshots"):
        raise ValueError("Only saved exports and snapshots can be downloaded here")
    if not path.is_file():
        raise KeyError("Export file was not found")
    return FileResponse(path, filename=path.name)
