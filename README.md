# Speech emotion study

A local research app comparing three speech emotion models and participant ratings against reference valence, arousal, and dominance (VAD) annotations.

## Setup

Use Node.js 22 or newer and npm. From the project root:

```sh
npm run install
npm run app
```

Installation streams package installation and download progress to the terminal. It installs the frontend, creates a local Python 3.12 environment, installs the application and inference packages, and downloads all three models plus their required backbones and the pinned Whisper wrapper. Model transfers show byte percentages; cached files are reused. The first installation needs internet access and roughly 12 GiB for model files, plus space for Python and packages. Interrupted model downloads resume when you rerun installation, and failures stop setup with the reported error.

`npm install` also performs the complete installation. `npm run app` repairs missing packages or model files before starting, then reports the localhost URL after both services are ready. Subsequent starts check cached files without downloading weights or contacting Hugging Face. Models load into memory only when a prediction batch runs.

Setup uses an existing uv installation when available and otherwise downloads the official uv bootstrap. Its tools and Python environment stay inside `.runtime/` and `.venv/`; model files use the standard Hugging Face cache (`HF_HOME` or `HF_HUB_CACHE` can relocate it). `.runtime/models/manifest.json` records the installed checkpoint and backbone revisions. Keep that manifest and the model cache for offline use. Delete the manifest and rerun installation to resolve newer checkpoints. `STUDY_PYTHON` can select a Python executable for bootstrapping.

The setup scripts support Apple Silicon macOS, Windows, and Linux on platforms with Python/PyTorch wheels. Current PyTorch versions do not publish Intel macOS wheels, so automatic model setup reports that limitation before downloading Python/model packages. CPU inference is the default and requires no GPU; fresh Linux/Windows installations use CPU PyTorch wheels. macOS wheels support CPU and MPS where the machine supports it. Existing PyTorch installations are reused. GPU acceleration remains optional, and actual inference speed and memory needs depend on the machine; the large Whisper model may exceed the RAM available on smaller machines.

Open http://127.0.0.1:5173 once the terminal reports that the app is ready. Both services bind to localhost. Stop both with Ctrl+C.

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

Setup installs the pinned core dependency versions from `requirements.lock` and the local project with its inference dependencies in editable mode. On Windows, use `.venv\Scripts\python.exe` wherever a manual command below or in the model guide uses `.venv/bin/python`.

`STUDY_DATA_DIR` and `STUDY_RUNTIME_DIR` can point to an isolated disposable workspace for manual checks. A separate [ten-clip demo Audio Pack](data/audio/DEMO.md) is included with illustrative reference ratings. These values are placeholders for trying the workflow, not validated emotion annotations or research results.
