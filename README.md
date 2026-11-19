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
- `data/ratings/master.csv`: one audio-first table of normalized reference, model, and participant scores.
- `data/ratings/clips/`: one detailed CSV per audio clip, including ratings and collection metadata.

Research records are stored in CSV. Detailed clip CSVs supply the scores. The master table is refreshed after every save and rebuilt at startup. 

## Workflow

- **Data:** choose an experiment, search its audio, and select a recording to listen and compare VAD scores. Choose ground truth, individual model and participant scores, or model and participant means. Score selections stay selected across recordings and reloads.
- **Setup:** assign eight Audio Packs for the listening checks, dimension-specific calibration, worked examples, combined calibration, and collection. Review any shared recordings, open the experiment, and enter the participant name. After the listening checks and single-dimension practice, **Full Examples** introduces the three human reference scores on the Self-Assessment Manikin (SAM) scales. Participants then enter their own three ratings in combined calibration. Passing three clips reaches the collection handoff.
- **Collect in existing single-pack experiments:** participants can see all three VAD scales while listening; ratings unlock after the clip finishes. Other screens stay inaccessible during collection. Use **End Session** to end an attempt after confirming that its responses will be discarded. After completion, return to Setup, enter the next participant, and choose **Run again**. Interrupted attempts are discarded; start a fresh session.

Click an audio file, Audio Pack, or experiment name in Setup or Data to edit it, then choose **Save** beside the name. Saved names appear throughout the app and persist after restarting. Press Enter to save or Escape to cancel; renaming leaves the audio, ratings, and experiment settings unchanged.

Only one experiment is open at a time. Close it when collection is finished; its data stays available. In **Closed experiments**, expand an experiment and choose **Reopen experiment** to collect more runs with the same settings and scores, or copy its settings to prepare a new experiment. Close any currently open experiment before reopening another. VAD input order stays consistent within each participant run. Older experiments retain their six-arrangement counterbalancing protocol.

See [data formats and collection procedure](docs/data.md) and [model setup and execution](docs/models.md).

## JSON

If a separate data folder contains old JSON records, migrate it once after setup:

```sh
.venv/bin/python -m app.migrate_csv
```

Set `STUDY_DATA_DIR` first when using a separate folder. Migration verifies every original record and WAV checksum before removing old JSON files. A recovery archive remains locally in `.runtime/before-csv-migration.zip`. Normal startup refuses mixed JSON/CSV storage instead of ignoring collected responses.

## Development

The frontend is organized around `Data`, `Setup`, and `Participant`, with `VadChart` rendering per-recording comparisons. The backend separates storage, catalog import, studies, model adapters/worker, and analysis; `main.py` wires their HTTP routes. Storage regression checks use Python's unittest. No test CI is included.

```sh
npm run build
.venv/bin/python -m compileall -q backend
PYTHONPATH=backend .venv/bin/python -m unittest discover -s backend/tests -v
```
