# Research data and workflow

## Import an Audio Pack

1. Obtain the dataset through its approved access process.
2. Create a CSV containing the selected clips and their consensus reference ratings:

```csv
clip_id,path,valence,arousal,dominance
MSP-PODCAST_example,Audios/MSP-PODCAST_example.wav,4.2,5.1,3.8
```

The names above are illustrative. Use the actual filenames and labels supplied with your corpus version. The app deliberately does not assume a public MSP download API, infer held-out status, or invent reference labels. Record the dataset version and partition in the dataset field and the selection rationale in pack notes.

3. In **Study setup**, provide one of:
   - A local corpus folder; `path` is relative to it.
   - A base HTTP(S) download URL; `path` is appended to it.
   - A direct ZIP/TAR archive URL. Exact paths are preferred; a unique basename also works.
4. Upload or paste the CSV, configure the **reference** scale, and import. Signed download links can be supplied; query strings and credentials are omitted from saved provenance. Login pages and browser cookies are not download APIs. If a source needs a special login flow, use an approved direct download link or a local corpus folder.

The backend downloads material, reads selected archive members without extracting the archive, validates audio, records SHA-256 hashes, and stores the selected files once. Failed imports do not publish a pack; already copied content-addressed audio may remain for reuse. Browser playback requires a browser-supported audio encoding; WAV is the recommended corpus format.

To revise a selection, inspect a saved pack, select existing clips, and save a new pack. To add new clips, import a new CSV. Saved packs and reference records are immutable through the UI.

## Configure and collect

There is one current experiment configuration. Saving settings again updates that configuration rather than creating a new version. Audio Packs retain versioned clip selections. Finish or clear practice sessions before changing the protocol; existing submitted ratings retain their original scale, and existing sessions retain their assigned order.

The default is one listen, three ratings from 1 through 7, and submit/next. Order is randomized independently per session and saved before the first clip. Participants see five SAM visual anchors per dimension beside the configured numerical response scale. This is an adaptation to the configured scale, not a claim that the original instrument prescribed seven response choices. Review instructions and scale anchors with the group before real collection. Artwork attribution is in `THIRD_PARTY_NOTICES.md`.

Use participant codes rather than names. Sessions default to **sandbox**; uncheck that option for real collection. No response is preselected. Each submission is saved immediately; a retry of the same submission is safe. Previous responses cannot be changed through the API.

After an interrupted listen, a session that exhausted its playback allowance cannot replay that clip. Start a replacement session if necessary and account for the incomplete session when analyzing results. Browser refresh preserves assigned order and submitted responses; it does not restart a consumed listen. This is supervised local software, not a tamper-proof playback system.

The researcher **Sessions & sandbox** view can reopen sessions and clear disposable sandbox records. Real ratings have no delete/edit UI. The analysis excludes sandbox data unless explicitly included.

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
- `D01V/A/D`, `D02V/A/D`, and so on for sandbox sessions.

Participant/demo columns use stable session identities. Clearing sandbox sessions does not reuse their numbers. Status and source-record/session columns identify the origin of each score. A participant code such as `DEMO-01` is preserved separately from its column identity `D01`.

Pack membership is the semicolon-separated list of pack IDs selecting that audio row. Each pack's definition, ordered membership, and reference IDs are saved as CSV metadata. The current experiment's pack chooses the reference for its clips; otherwise the latest saved reference is displayed. Every reference remains in the detailed CSVs. The master shows the most recently saved prediction per model and includes its record ID; earlier model configurations remain in the detail CSV and the existing analysis view.

### Detailed clip tables

Each saved reference, model prediction, and participant response has its own row with `record_type`, `rater_id`, `status`, normalized `V/A/D`, and original `raw_V/raw_A/raw_D`. Model rows retain exact checkpoint/configuration information, and participant rows retain session, original scale, trial position, and timestamps. A clip metadata row retains audio format and source provenance.

To preserve the existing participant interface without extra storage files, these CSVs also contain operational metadata rows for packs, the current configuration, sessions (including order and playback progress), and model batches. A pack/configuration/batch is stored once in the CSV for its pack's first clip; a session is stored once in its first assigned clip. `record_type` distinguishes those rows from ratings. They do not contribute observations to metrics.

Metadata columns use paths such as `configuration/revision [str]` and `scale/minimum [int]`. The bracketed types preserve strings, numbers, booleans, nulls, and lists exactly when reopening a CSV. List indices appear in paths; container columns preserve empty lists/dictionaries. VAD columns remain ordinary numeric cells. An empty string is encoded as `\0`, and an initial backslash is escaped with another backslash. Irrelevant metadata columns may be empty; missing score cells use explicit tokens.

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

Zero is always a numerical rating. Score cells never use empty strings or zero to mean missing. `INVALID` and `SKIPPED` are reserved for future explicit validation/exclusion workflows; the current API rejects invalid participant submissions before saving and does not offer a skip action. Demo exclusion is controlled by sandbox metadata, not by replacing valid numbers with a missing-value token.

### Saving and recovery

The app saves the detailed CSV first, then refreshes the master. Writes replace complete files atomically, and a local ignored lock serializes API/worker writes. The master is regenerated at startup, repairing an interruption between the two writes. After manual CSV changes or pulling research records, restart the app. Do not edit or pull into an actively collecting workspace. Master score cells are a summary; edit detailed records if a correction is intentionally required.

Collect real sessions on one designated machine with one API process. Git does not coordinate simultaneous collection on multiple computers. Keep WAVs, all detailed CSVs, and the master together when moving the study. See the README for migration of older JSON workspaces.

The existing **Save database snapshot** button now creates a ZIP of the master and detailed CSVs. It does not include audio. **Export tables and figures** saves the current analysis selection as `ratings.csv`, `metrics.csv`, `selection.csv`, and PNG/PDF figures. Those optional exports/snapshots go in `data/experiments/exports/` and `data/experiments/snapshots/`; they are not additional underlying records. Neither action stages, commits, or pushes anything.

Include audio and supplied labels in repository sharing only where the dataset agreement permits it.

## Comparisons

Reference and participant ratings retain their original values and scale. Normalization is `(value - minimum) / (maximum - minimum)`. Model outputs are named V/A/D fields; finite outputs outside the approximate 0–1 range are preserved and flagged instead of silently clipped.

MAE and Lin's CCC are computed for each dimension against the pack's referenced consensus labels, using population moments consistently. Each participant session and model configuration is separate. Missing results are not filled in; N shows the paired count. CCC is undefined with fewer than two pairs or a zero denominator and is exported as null. Filtering by one clip consequently produces MAE but no CCC.

The researcher filters affect both dashboard metrics and exports. Matching cached predictions count once per configuration/clip. Distinct checkpoint, preprocessing, library, or device configurations appear separately, even for the same model name. The detailed CSVs preserve raw and normalized ratings, reference values, session metadata, and model provenance. Metrics are calculated on request, not stored as canonical ratings; explicit exports can save a results snapshot.
