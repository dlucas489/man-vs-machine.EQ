# Speech emotion study

A local research app comparing three speech emotion models and participant ratings against reference valence, arousal, and dominance (VAD) annotations.

## Setup

Use Python 3.11 or 3.12 and Node.js 22 or newer.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
npm install
npm run app
```

Open http://127.0.0.1:5173. Both services bind to localhost. Stop both with Ctrl+C.
On Windows, activate `.venv\Scripts\activate` instead. `STUDY_PYTHON` can select another Python executable.

## Layout

- `backend/app/`: import, experiment, collection, inference, and analysis modules.
- `frontend/src/`: participant and researcher interfaces.
- `data/audio/`: selected audio and Audio Pack manifests.
- `data/experiments/`: protocols, assigned session orders, and exported analysis.
- `data/ratings/`: reference annotations, participant responses, and model predictions.

Research records are explicit JSON files. SQLite is a local, rebuildable index in `.runtime/`, not a second archive. Dataset access and redistribution must follow the supplied agreement.
