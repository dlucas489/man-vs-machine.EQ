# Speech emotion study

A local research app comparing three speech emotion models and participant ratings against reference valence, arousal, and dominance (VAD) annotations.

## Setup

Use Node.js 22 or newer, plus either uv or a Python installation with pip (the system Python on macOS is sufficient to bootstrap).

```sh
npm install
npm run app
```

`npm install` installs the frontend dependencies, creates `.venv`, and installs the Python application dependencies. Setup obtains Python 3.12 through uv if needed; uv itself is installed inside `.runtime/bootstrap/` when it is not already available. It does not change your system Python or install global Python packages. The first setup needs internet access.

`npm run setup` is an alias for the complete installation. `npm run app` also repairs a missing Python environment or missing frontend dependencies before starting. Existing working environments are reused, with no activation command required. `STUDY_PYTHON` can select a Python executable with pip for bootstrapping uv.

Open http://127.0.0.1:5173. Both services bind to localhost. Stop both with Ctrl+C.

## Layout

- `backend/app/`: import, experiment, collection, inference, and analysis modules.
- `frontend/src/`: participant and researcher interfaces.
- `data/audio/files/`: selected audio recordings.
- `data/ratings/master.csv`: one audio-first table of normalized reference, model, participant, and demo scores.
- `data/ratings/clips/`: one detailed CSV per audio clip, including ratings and collection metadata.

Research records are stored directly in CSV; no JSON research files or SQLite database are needed. Detailed clip CSVs supply the authoritative scores. The master table is refreshed after every save and rebuilt at startup. WAV files, detailed CSVs, and the master CSV belong in version control where dataset agreements permit sharing.

## Researcher workflow

1. **Study setup:** import an Audio Pack from an approved source and a selected reference CSV.
2. Save the current experiment settings: pack, instructions, scale, clip order, and replay policy. Saving again updates those settings.
3. **Model predictions:** collect the three models' outputs before participant collection.
4. Start sandbox sessions to review the flow; start real sessions with sandbox unchecked.
5. **Review ratings:** filter by experiment, participant/model, and clip; listen and inspect records.
6. Export tables and figures, or use the existing snapshot button for a ZIP of the CSV records. Version the saved files explicitly.

See [data formats and collection procedure](docs/data.md) and [model setup and execution](docs/models.md).

## Existing JSON workspaces

The included demo has already been migrated: all ten WAVs, 30 model predictions, ten illustrative references, and the completed demo session with its ten responses are preserved. Stop the app before switching storage versions. If a separate data folder still contains the old JSON records, migrate it once after setup:

```sh
.venv/bin/python -m app.migrate_csv
```

Set `STUDY_DATA_DIR` first when using a separate folder. Migration verifies every original record and WAV checksum before removing old JSON files. A recovery archive remains locally in `.runtime/before-csv-migration.zip`. Normal startup refuses mixed JSON/CSV storage instead of ignoring collected responses.

## Development

The frontend is organized by task: `Setup`, `Participant`, `Review`, `Models`, and `Sessions`. The backend separates storage, catalog import, studies, model adapters/worker, and analysis; `main.py` wires their HTTP routes. No automated test framework or test CI is included.

```sh
npm run build
.venv/bin/python -m compileall -q backend
```

The build checks TypeScript and bundles the frontend. Interactive development runs through `npm run app`; FastAPI's endpoint reference is available at http://127.0.0.1:8000/docs. The interface is intended for supervised localhost use, with no individual researcher accounts.

Setup installs the pinned core dependency versions from `requirements.lock` and the local project in editable mode. On Windows, use `.venv\Scripts\python.exe` wherever a manual command below or in the model guide uses `.venv/bin/python`.

`STUDY_DATA_DIR` and `STUDY_RUNTIME_DIR` can point to an isolated disposable workspace for manual checks. A separate [ten-clip demo Audio Pack](data/audio/DEMO.md) is included with illustrative reference ratings. These values are placeholders for trying the workflow, not validated emotion annotations or research results.
