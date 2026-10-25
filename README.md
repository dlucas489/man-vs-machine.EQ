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

## Researcher workflow

1. **Study setup:** import an Audio Pack from an approved source and a selected reference CSV.
2. Save an experiment with the pack, instructions, scale, clip order, and replay policy.
3. **Model predictions:** collect the three models' outputs before participant collection.
4. Start sandbox sessions to review the flow; start real sessions with sandbox unchecked.
5. **Review ratings:** filter by experiment, participant/model, and clip; listen and inspect records.
6. Export tables and figures, or save a database snapshot. Version the saved files explicitly.

See [data formats and collection procedure](docs/data.md) and [model setup and execution](docs/models.md).

## Development

The frontend is organized by task: `Setup`, `Participant`, `Review`, `Models`, and `Sessions`. The backend separates storage, catalog import, studies, model adapters/worker, and analysis; `main.py` wires their HTTP routes. No automated test framework or test CI is included.

```sh
npm run build
python -m compileall -q backend
```

The build checks TypeScript and bundles the frontend. Interactive development runs through `npm run app`; FastAPI's endpoint reference is available at http://127.0.0.1:8000/docs. The interface is intended for supervised localhost use, with no individual researcher accounts.

`requirements.lock` captures the core Python dependency versions used for this implementation. For a matching core environment, install it before the editable project:

```sh
python -m pip install -r requirements.lock
python -m pip install -e .
```

`STUDY_DATA_DIR` and `STUDY_RUNTIME_DIR` can point to an isolated disposable workspace for manual checks. No sample emotion annotations or participant/model results are included in the repository.
