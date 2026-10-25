"""Project paths; STUDY_DATA_DIR allows a separate collection workspace."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("STUDY_DATA_DIR", ROOT / "data")).resolve()
RUNTIME = Path(os.environ.get("STUDY_RUNTIME_DIR", ROOT / ".runtime")).resolve()
CATEGORIES = {
    "clips": "audio/clips",
    "packs": "audio/packs",
    "experiments": "experiments/protocols",
    "sessions": "experiments/sessions",
    "reference": "ratings/reference",
    "participants": "ratings/participants",
    "runs": "ratings/models/runs",
    "predictions": "ratings/models/predictions",
}
