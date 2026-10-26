"""Local API. Participant routes expose only the current trial and protocol."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from . import analysis, catalog, inference, studies
from .config import DATA
from .schemas import (
    ExperimentInput,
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
    return {
        "packs": store.list("packs"),
        "experiments": store.list("experiments"),
        "sessions": store.list("sessions"),
        "runs": inference.runs(),
        "inference": inference.model_status(),
    }


@app.post("/api/packs/import")
def import_pack(request: PackImport):
    # Download and audio errors should be actionable in the researcher interface.
    try:
        return catalog.import_pack(request)
    except (ValueError, KeyError):
        raise
    except Exception as error:
        raise ValueError(
            f"Import failed ({type(error).__name__}). Check the source, access, and CSV paths. No pack was published."
        ) from error


@app.post("/api/packs/selection")
def select_pack(request: PackSelection):
    return catalog.select_pack(request)


@app.get("/api/packs/{pack_id}")
def pack_detail(pack_id: str):
    return catalog.pack_detail(pack_id)


@app.post("/api/experiments")
def create_experiment(request: ExperimentInput):
    return studies.create_experiment(request)


@app.post("/api/sessions")
def create_session(request: SessionInput):
    return studies.create_session(request)


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str):
    return studies.session_view(session_id)


@app.post("/api/sessions/{session_id}/play")
def play(session_id: str, request: TrialInput):
    return studies.start_playback(session_id, request.position)


@app.post("/api/sessions/{session_id}/ended")
def ended(session_id: str, request: TrialInput):
    return studies.finish_playback(session_id, request.position)


@app.post("/api/sessions/{session_id}/ratings")
def rate(session_id: str, request: RatingInput):
    return studies.submit_rating(session_id, request)


@app.delete("/api/sandbox")
def clear_sandbox():
    return studies.clear_sandbox()


@app.get("/api/audio/{clip_id}")
def audio(clip_id: str):
    clip = store.get("clips", clip_id)
    return FileResponse(DATA / clip["file"])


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
