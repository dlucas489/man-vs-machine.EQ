# Research data and workflow

## Create an Audio Pack

1. Obtain the dataset through its approved access process.
2. Create a CSV containing the selected clips and their consensus reference ratings:

```csv
clip_id,path,valence,arousal,dominance
MSP-PODCAST_example,Audios/MSP-PODCAST_example.wav,4.2,5.1,3.8
```

The names above are illustrative. Use the actual filenames and labels supplied with your corpus version. The app does not assume a public MSP download API, infer held-out status, or invent reference labels. Record the dataset version and partition in the dataset field and the selection rationale in pack notes.

3. In **Setup → Create Audio Pack**, choose **Import new audio** and provide one of:
   - A local corpus folder; `path` is relative to it.
   - A base HTTP(S) download URL; `path` is appended to it.
   - A direct ZIP/TAR archive URL. Exact paths are preferred; a unique basename also works.
4. Upload or paste the CSV, check the reference scale, and create the pack. Signed download links can be supplied; query strings and credentials are omitted from saved provenance. If a source needs a browser login, use an approved direct download link or a local corpus folder.

The backend validates audio, records SHA-256 hashes, and stores selected files once. Archives are read without extracting them. Failed audio imports do not publish a pack; copied content-addressed audio may remain for reuse. WAV is the recommended browser-compatible corpus format.

To reuse recordings, choose **Select existing clips**, select a source pack, and save the desired subset as a new pack. Existing packs and reference records stay unchanged.

Creation also prepares audEERING, Odyssey, and Whisper scores for every clip. Existing saved scores are reused automatically; missing combinations run in the background. Setup shows preparation progress and errors. A pack becomes **Ready** only when every clip has all three scores. **Retry preparation** retains successful results. There is no model-selection step. All audio remains complete; select clips within Whisper's 3–15 second range.

## Open an experiment

New experiments use eight handcrafted Audio Packs in this order: Sound Check, Speech Check, Valence 1D, Arousal 1D, Dominance 1D, Full Examples, Combined 3D Calibration, and Collection. Setup lists the eligible packs for each role. It flags recordings shared between roles and lets you proceed. In a new experiment, the first two clips of each 1D pack are worked examples. Subsequent clips supply the scored practice. A two-clip pack supplies one example and one practice clip. Previously opened experiments keep their saved example and practice assignments. Full Examples is the listening-only set. Opening the experiment saves the pack assignments, clip roles, reference IDs, collection model scores, and 1–5 half-point scale.

At welcome, the participant can play or pause the looping tone. Five correct responses pass Sound Check, with two or three tones and the remaining responses silent. A miss draws a fresh clip of the same type and retains the correct count. If that pool runs out, **Restart** returns to the welcome screen.

In Speech Check, the participant identifies one tone, one silence, and one clip of English speech in shuffled order. The first attempt draws from clips unused in Sound Check and excludes the preview tone. All three choices unlock after the same listening interval, set by the longest clip in the Speech Check pack. A miss keeps the earlier correct answers and draws another recording of the missed type. When a required type runs out, **Restart** returns to the completed Sound Check checkpoint. The participant can then start a fresh Speech Check using the full assigned pack.

After Speech Check, one screen confirms the equipment checks and explains the task of rating the emotion conveyed by the speaker. The next screen introduces the Self-Assessment Manikin (SAM) with Figure 1, showing all three scales from 1 to 5 with half-points.

Valence, arousal, and dominance each have a separate lesson. The participant reads the definition and can listen to both worked examples, with their reference scores visible. The higher-scoring example appears first. Once the participant has listened to every example in the lesson, they rate an unheard practice clip. One rating within ±1 point of the human annotator mean rounded to the nearest half-point passes the dimension, including either boundary. The feedback reads **Correct.** or **Try Again** and highlights the reference on the scale.

A miss draws a fresh practice clip from that dimension. If the assigned practice clips run out, **Restart** begins the same dimension again and preserves the completed stages. Practice responses stay out of the study ratings.

After dominance practice, a **Full Examples** introduction explains how a single voice can be rated on three dimensions and what the human reference scores represent. Participants then hear the examples in the order saved when the experiment opened. Each screen shows one clip with the human reference scores for valence, arousal, and dominance marked on the three SAM scales. Participants can replay the clip or continue after one complete listen. They enter no ratings during this stage.

In **Combined 3D Calibration**, participants hear a practice clip and submit valence, arousal, and dominance together. The human reference scores appear after submission. Each dimension passes within ±1 point, inclusive, of its half-point reference. Two or three passing dimensions earn one clip of credit. The feedback marks the participant’s selection and highlights each reference.

The assigned pack must contain at least three distinct recordings for a participant to start the experiment. Three different passing clips complete calibration. Clips are shuffled and drawn without replacement. A miss preserves earlier credit. If the pack runs out first, **Restart** returns to the combined-calibration instructions and makes only unpassed recordings available for the next attempt. Calibration responses stay out of the study ratings. After calibration, the collection instructions show the number of study clips and the allowed listens per clip. **Begin** opens the first collection clip.

Previously saved single-pack experiments use their saved settings and start at the first collection clip.

Only one experiment can be open at a time. **Close experiment** ends collection while retaining its data. A closed experiment cannot collect more participants; **Copy settings for next experiment** fills a new configuration for review before opening it.

## Collect participant ratings

Enter a participant name in Setup and choose **Start collecting**. Only one participant runs at a time. Collect hides researcher navigation and blocks navigation to Data or Setup until the researcher returns from the completion or discarded-session screen.

The three rating scales remain visible before and during playback, with their inputs disabled until the clip finishes. During an allowed replay, inputs lock again and retain any selected ratings. No response is preselected; all three dimensions are required before submitting. Each submission is saved immediately, and submitted responses cannot be edited. Five SAM pictorial anchors accompany each configured numerical scale. This adapts the artwork to the response scale; artwork attribution is in `THIRD_PARTY_NOTICES.md`.

In eight-pack experiments, each collection clip independently receives one of the six possible VAD orders. Adjacent clips can receive the same order. Replaying a clip keeps its order, and the saved response records the order shown alongside the three named ratings. The experiment’s clip-order setting determines the sequence of recordings separately.

Single-pack experiments retain their original protocol. Fixed order presents valence, arousal, then dominance. Random order shuffles the scales once per participant. Single-pack experiments saved before the input-order setting was introduced cycle through all six permutations across completed runs.

The final submission opens the thank-you screen. The participant stays there and notifies the researcher. To start the next run, the researcher chooses **Researcher: return to Setup**, enters the next participant name, and selects **Run again**. Separate runs remain separate records even when a name is reused.

There is no resume or recovery flow for an interrupted participant attempt. Reloading or leaving the app, a playback or submission failure, or **End and discard** ends the attempt and removes its responses. An unfinished attempt left by an interrupted process is discarded on startup. Start a fresh session after resolving the interruption. Completed sessions are retained and are the only participant records included in Data.

## Explore Data

Data opens the current experiment, or the most recently closed experiment when none is open. Choose another experiment from the selector. Search the audio list and select a recording for playback and its VAD graph.

The graph compares ground truth, models, and participants on a normalized 0–1 scale. Select any combination of individual scores, **Model mean**, and **Participant mean**. Each mean uses all available scores in its group for that recording, with counts shown, regardless of which individual scores are selected. Selections are saved per experiment and persist when switching recordings or reloading. Markers form compact groups for each dimension, with distinct shapes and horizontal spacing to keep matching values visible. Hover or focus a marker for its exact score. Missing scores say **Not collected**; values outside 0–1 are marked at the axis boundary and retain their exact numbers in the tables. Expand individual scores for full stored normalized and original values.

## CSV storage

```text
data/
├── audio/
│   └── files/                 # Selected audio, stored once
└── ratings/
    ├── master.csv             # One row per audio clip, all normalized scores
    └── clips/
        └── <clip_id>.csv       # Scores and metadata for that clip
```

The CSVs are the saved records. There are no underlying JSON research files or database. Audio filenames use SHA-256 checksums; the original names and provenance remain in the detailed CSVs. A changed recording gets a new clip ID. Multiple Audio Packs can select the same rows and reuse the same stored recording.

### Master table

`master.csv` contains `clip_id`, `audio_name`, `audio_path` (relative to `data/`), checksum, duration, pack membership, reference identity, and these normalized score groups:

- `GtruthV`, `GtruthA`, `GtruthD`.
- `audEERING_V/A/D`, `Odyssey_V/A/D`, `Whisper_V/A/D`.
- `P01V/A/D` through `P06V/A/D`, with additional participant columns if needed.
- Older workspaces may also contain `D01V/A/D`, `D02V/A/D`, and other legacy demo columns.

Participant columns use stable session identities, separate from the entered participant name. New runs use `P` identities; discarded identities are not reused. Status and source-record/session columns identify the origin of each score. Legacy demo records retain their original `D` identities when present.

Pack membership is the semicolon-separated list of pack IDs selecting that audio row. Each pack's definition, ordered membership, and reference IDs are saved as CSV metadata. The latest experiment's pack chooses the master's reference for its clips; otherwise the latest saved reference is displayed. Every reference remains in the detailed CSVs. The master shows the most recently saved prediction per model and includes its record ID; earlier configurations remain in the detail CSV. Data uses the reference and prediction records frozen when the selected experiment opened, so it can differ from the master's latest-score summary.

### Detailed clip tables

Each saved reference, model prediction, and participant response has its own row with `record_type`, `rater_id`, `status`, normalized `V/A/D`, and original `raw_V/raw_A/raw_D`. Model rows retain exact checkpoint/configuration information, and participant rows retain session, original scale, trial position, and timestamps. A clip metadata row retains audio format and source provenance.

These CSVs also contain operational metadata rows for packs, experiments (including lifecycle and frozen comparison records), sessions (including clip order, VAD order, and playback progress), and model batches. A pack/experiment/batch is stored once in the CSV for its pack's first clip; a session is stored once in its first assigned clip. `record_type` distinguishes those rows from ratings. They do not contribute observations to metrics.

Metadata columns use paths such as `configuration/revision [str]` and `scale/minimum [int]`. The bracketed types preserve strings, numbers, booleans, nulls, and lists exactly when reopening a CSV. List indices appear in paths; container columns preserve empty lists/dictionaries. VAD columns remain ordinary numeric cells. An empty string is encoded as `\0`, and an initial backslash is escaped with another backslash. Irrelevant metadata columns may be empty; missing score cells use explicit tokens.

### Participant demographics

Researchers can enter age in whole years and sex (Male or Female) when starting a participant in Setup. Both fields are optional. The Data tab lists demographics for completed sessions under **Participants**, using the same participant IDs as the score comparisons.

Age and sex are saved once on the session row in the Git-tracked detailed CSVs and are included in snapshots. When teammates pull the updated study records from GitHub, they can open the experiment in the Data tab to see the saved values. Missing values, including those in older sessions, display as “Not recorded.”

### Status values

| Value | Meaning |
| --- | --- |
| `OK` | A saved numerical rating is available. |
| `NOT_COLLECTED` | No response or prediction has been saved. |
| `QUEUED` | An inference batch is awaiting execution. |
| `RUNNING` | An inference batch is processing the selected model. |
| `ERROR` | Inference failed or was interrupted; the error column/batch records the reason. |
| `OUT_OF_RANGE` | The publisher returned a finite score outside 0–1; the original number is preserved. |
| `NOT_APPLICABLE` | A field does not apply, or the clip was not assigned to that session. |

Zero is always a numerical rating. Score cells never use empty strings or zero to mean missing. `INVALID` and `SKIPPED` are reserved for future explicit validation/exclusion workflows; the current API rejects invalid participant submissions before saving and does not offer a skip action.

### Saving and maintenance

The app saves the detailed CSV first, then refreshes the master. Writes replace complete files atomically, and a local ignored lock serializes API/worker writes. The master is regenerated at startup, repairing an interruption between the two writes. After manual CSV changes or pulling research records, restart the app. Do not edit or pull into an actively collecting workspace. Master score cells are a summary; edit detailed records if a correction is intentionally required.

Collect participants on one designated machine with one API process. Git does not coordinate simultaneous collection on multiple computers. Keep WAVs, all detailed CSVs, and the master together when moving the study. See the README for migration of older JSON workspaces.

Optional API exports remain available: `/api/snapshot` creates a ZIP of the master and detailed CSVs without audio; `/api/analysis/{experiment_id}/export` saves `ratings.csv`, `metrics.csv`, `selection.csv`, and PNG/PDF figures for its filters. These are not controls in the Data interface. Outputs go in `data/experiments/exports/` and `data/experiments/snapshots/`; they are not additional underlying records and do not change Git state.

Include audio and supplied labels in repository sharing only where the dataset agreement permits it.

## Explicit participant reset

For an intentional one-time reset, stop the app and run this command from the project root:

```sh
PYTHONPATH=backend .venv/bin/python -m app.clear_participants --confirm
```

It deletes every participant session and rating, including completed and legacy demo runs. It preserves audio, references, model outputs, packs, and experiment configurations. Normal startup never runs this reset: it removes only unfinished attempts. Keep a copy of the CSVs first if these participant records need to be retained elsewhere.

## Comparison calculations

Reference and participant ratings retain their original values and scale. Normalization is `(value - minimum) / (maximum - minimum)`. Model outputs are named V/A/D fields; finite outputs outside the approximate 0–1 range are preserved and flagged instead of silently clipped. Per-clip means in Data are descriptive comparisons, calculated independently for each dimension from available scores.

The analysis/export API also computes MAE and Lin's CCC for each dimension against the selected experiment's reference labels, using population moments consistently. Each participant session and model configuration is separate; only completed participant sessions contribute. Missing results are not filled in, and N shows the paired clip count. CCC is undefined with fewer than two pairs or a zero denominator and is exported as null. A one-clip selection therefore has absolute error but no CCC.

Each experiment uses its frozen model prediction records; cached predictions are not duplicated as new observations. Detailed CSVs retain raw and normalized ratings, reference values, session metadata, and model provenance. Metrics are calculated on request, not stored as canonical ratings; explicit exports can save a results snapshot.
