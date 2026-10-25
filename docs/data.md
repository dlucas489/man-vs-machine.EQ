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

An experiment references one pack and freezes its instructions, scale, ordering policy, and playback allowance. Copying settings creates another experiment; it does not edit existing sessions.

The default is one listen, three ratings from 1 through 7, and submit/next. Order is randomized independently per session and saved before the first clip. Participants see five SAM visual anchors per dimension beside the configured numerical response scale. This is an adaptation to the configured scale, not a claim that the original instrument prescribed seven response choices. Review instructions and scale anchors with the group before real collection. Artwork attribution is in `THIRD_PARTY_NOTICES.md`.

Use participant codes rather than names. Sessions default to **sandbox**; uncheck that option for real collection. No response is preselected. Each submission is saved immediately; a retry of the same submission is safe. Previous responses cannot be changed through the API.

After an interrupted listen, a session that exhausted its playback allowance cannot replay that clip. Start a replacement session if necessary and account for the incomplete session when analyzing results. Browser refresh preserves assigned order and submitted responses; it does not restart a consumed listen. This is supervised local software, not a tamper-proof playback system.

The researcher **Sessions & sandbox** view can reopen sessions and clear disposable sandbox records. Real ratings have no delete/edit UI. The analysis excludes sandbox data unless explicitly included.

## Files and SQLite

```text
data/
├── audio/
│   ├── files/                 # Content-addressed selected audio
│   ├── clips/                 # Audio metadata and checksums
│   └── packs/                 # Pack manifests and reference links
├── experiments/
│   ├── protocols/             # Immutable experiment definitions
│   ├── sessions/              # Assigned order and playback/progress state
│   ├── exports/               # CSV, JSON, PNG, PDF analysis outputs
│   └── snapshots/             # Explicit SQLite backups
└── ratings/
    ├── reference/             # Original labels, scales, normalized values
    ├── participants/          # One file per submitted triplet
    └── models/
        ├── runs/              # Batch status, revisions, errors, cache usage
        └── predictions/       # One file per audio/model configuration
```

JSON records are authoritative and replaced atomically. SQLite in `.runtime/study.sqlite3` is a query index rebuilt from those files at startup. A clone containing the saved research files reconstructs its own index automatically. Restart after pulling new research files; do not pull into an actively collecting session.

**Save database snapshot** uses SQLite's backup API. **Export tables and figures** saves the exact current analysis selection. Neither action stages, commits, or pushes anything. Commit the current research files explicitly when ready; previous commits are not the data archive. Include licensed audio and supplied labels only where the dataset agreement permits that repository sharing.

Collect real sessions on one designated machine and use one API process. Git combines code changes; it does not coordinate simultaneous independent writes to a shared experiment dataset. Model inference runs in a separate process on the same local workspace.

## Comparisons

Reference and participant ratings retain their original values and scale. Normalization is `(value - minimum) / (maximum - minimum)`. Model outputs are named V/A/D fields; finite outputs outside the approximate 0–1 range are preserved and flagged instead of silently clipped.

MAE and Lin's CCC are computed for each dimension against the pack's referenced consensus labels, using population moments consistently. Each participant session and model configuration is separate. Missing results are not filled in; N shows the paired count. CCC is undefined with fewer than two pairs or a zero denominator and is exported as null. Filtering by one clip consequently produces MAE but no CCC.

The researcher filters affect both dashboard metrics and exports. Matching cached predictions count once per configuration/clip. Distinct checkpoint, preprocessing, library, or device configurations appear separately, even for the same model name. Exports contain raw and normalized ratings, reference values, stable identifiers, and the selected protocol/provenance.
