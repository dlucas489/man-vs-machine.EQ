# Speech emotion study

A local research app comparing three speech emotion models and participant ratings against reference valence, arousal, and dominance (VAD) annotations.

## Setup

Use Node.js 22 or newer and npm. From the project root:

```sh
npm run install
npm run app
```

Installation streams package installation and download progress to the terminal. It installs the frontend, creates a local Python 3.12 environment, installs the application and inference packages, and downloads all three models plus their backbones and the Whisper wrapper. First installation requires ~12GB and internet access. Interrupted model downloads resume upon rerun, failures stop setup with the reported error.

Subsequent starts check cached files without downloading weights or contacting Hugging Face. Models load into memory only when a prediction batch runs.

Setup uses an existing uv installation when available, else downloads the official uv bootstrap. Its tools and Python environment stay inside `.runtime/` and `.venv/`; model files use the standard Hugging Face cache. `.runtime/models/manifest.json` records the installed checkpoint and backbone revisions. Keep that manifest and the model cache for offline use. Delete the manifest and rerun installation to resolve newer checkpoints. `STUDY_PYTHON` can select a Python executable for bootstrapping.

Open http://127.0.0.1:5173 once the terminal reports that the app is ready. Both services bind to localhost. Stop both with Ctrl+C.

## Layout

- `backend/app/`: import, experiment, collection, inference, and analysis modules.
- `frontend/src/`: participant and researcher interfaces.
- `data/audio/files/`: selected audio recordings.
- `data/ratings/master.csv`: one audio-first table of normalized reference, model, participant, and demo scores.
- `data/ratings/clips/`: one detailed CSV per audio clip, including ratings and collection metadata.

Research records are stored in CSV. Detailed clip CSVs supply the scores. The master table is refreshed after every save and rebuilt at startup. 

## Workflow

1. **Study setup:** import an Audio Pack from an approved source and a selected reference CSV. (Subject to change w/ MSP Podcast access)
2. Save the current experiment settings: pack, instructions, scale, clip order, and replay policy. Saving again updates those settings.
3. **Model predictions:** collect the three models' outputs before participant collection.
4. Sandbox sessions are for reviewing the flow.
5. **Review ratings:** filter by experiment, participant/model, and clip; listen and inspect records.
6. Use the snapshot button for a ZIP of the CSV records.

See [data formats and collection procedure](docs/data.md) and [model setup and execution](docs/models.md).

## JSON

If a separate data folder contains old JSON records, migrate it once after setup:

```sh
.venv/bin/python -m app.migrate_csv
```

Set `STUDY_DATA_DIR` first when using a separate folder. Migration verifies every original record and WAV checksum before removing old JSON files. A recovery archive remains locally in `.runtime/before-csv-migration.zip`. Normal startup refuses mixed JSON/CSV storage instead of ignoring collected responses.

## Development

The frontend is organized by task: `Setup`, `Participant`, `Review`, `Models`, and `Sessions`. The backend separates storage, catalog import, studies, model adapters/worker, and analysis; `main.py` wires their HTTP routes. Storage regression checks use Python's unittest. No test CI is included.

```sh
npm run build
.venv/bin/python -m compileall -q backend
PYTHONPATH=backend .venv/bin/python -m unittest discover -s backend/tests -v
```
