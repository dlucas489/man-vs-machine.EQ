"""The audio-first master table, rebuilt from detailed clip CSVs."""

DIMENSIONS = ("valence", "arousal", "dominance")
MODEL_COLUMNS = {"wav2vec2": "audEERING", "wavlm": "Odyssey", "whisper": "Whisper"}
NOT_COLLECTED = "NOT_COLLECTED"


def master_table(records):
    def category(name):
        return [record for (kind, _), record in records.items() if kind == name]

    clips = sorted(category("clips"), key=lambda clip: clip["id"])
    packs = category("packs")
    sessions = category("sessions")
    references = category("reference")
    predictions = category("predictions")
    ratings = category("participants")
    runs = sorted(category("runs"), key=lambda run: (run["created_at"], run["id"]))
    experiments = sorted(category("experiments"), key=lambda item: item["created_at"])
    active_pack = experiments[-1]["pack_id"] if experiments else None
    selected_references = {
        item["clip_id"]: item["reference_id"]
        for pack in packs
        if pack["id"] == active_pack
        for item in pack["items"]
    }
    people = sorted(
        {f"P{index:02}" for index in range(1, 7)}
        | {session["csv_rater_id"] for session in sessions}
    )
    columns = [
        "clip_id",
        "audio_name",
        "audio_path",
        "sha256",
        "duration_seconds",
        "audio_packs",
        "reference_id",
    ]
    columns += [f"Gtruth{short}" for short in ("V", "A", "D")]
    for label in MODEL_COLUMNS.values():
        columns += [f"{label}_{short}" for short in ("V", "A", "D")]
        columns += [f"{label}_status", f"{label}_record_id", f"{label}_error"]
    for person in people:
        columns += [f"{person}{short}" for short in ("V", "A", "D")]
        columns += [f"{person}_status", f"{person}_session_id"]
    rows = []
    for clip in clips:
        memberships = [
            pack
            for pack in packs
            if any(item["clip_id"] == clip["id"] for item in pack["items"])
        ]
        matching = [ref for ref in references if ref["clip_id"] == clip["id"]]
        reference = next(
            (
                ref
                for ref in matching
                if ref["id"] == selected_references.get(clip["id"])
            ),
            None,
        )
        if reference is None and matching:
            reference = max(
                matching, key=lambda item: (item.get("created_at", ""), item["id"])
            )
        source = (reference or {}).get("source_id", clip["id"])
        row = {
            "clip_id": clip["id"],
            "audio_name": clip.get("name") or source,
            "audio_path": clip["file"],
            "sha256": clip["sha256"],
            "duration_seconds": clip["duration"],
            "audio_packs": ";".join(pack["id"] for pack in memberships)
            or "NOT_APPLICABLE",
            "reference_id": reference["id"] if reference else NOT_COLLECTED,
        }
        for name, short in zip(DIMENSIONS, ("V", "A", "D")):
            row[f"Gtruth{short}"] = (
                reference["normalized"][name] if reference else NOT_COLLECTED
            )
        for model, label in MODEL_COLUMNS.items():
            matching_predictions = [
                item
                for item in predictions
                if item["clip_id"] == clip["id"] and item["model"] == model
            ]
            prediction = (
                max(
                    matching_predictions,
                    key=lambda item: (item["created_at"], item["id"]),
                )
                if matching_predictions
                else None
            )
            status, error = "OK" if prediction else NOT_COLLECTED, "NOT_APPLICABLE"
            if prediction and prediction.get("outside_unit_interval"):
                status = "OUT_OF_RANGE"
            relevant_runs = [
                run
                for run in runs
                if model in run["models"]
                and any(pack["id"] == run["pack_id"] for pack in memberships)
            ]
            if not prediction and relevant_runs:
                run = relevant_runs[-1]
                errors = [
                    item["error"]
                    for item in run["errors"]
                    if item.get("model", model) == model
                    and item.get("clip_id", clip["id"]) == clip["id"]
                ]
                if errors:
                    status, error = "ERROR", "; ".join(errors)
                else:
                    status = {
                        "pending": "QUEUED",
                        "running": "RUNNING",
                        "failed": "ERROR",
                        "interrupted": "ERROR",
                    }.get(run["status"], NOT_COLLECTED)
                    if status == "ERROR":
                        error = f"Batch {run['status']}; no prediction saved"
            row[f"{label}_status"] = status
            row[f"{label}_error"] = error
            row[f"{label}_record_id"] = prediction["id"] if prediction else status
            for name, short in zip(DIMENSIONS, ("V", "A", "D")):
                row[f"{label}_{short}"] = (
                    prediction["normalized"][name] if prediction else status
                )
        for person in people:
            session = next(
                (item for item in sessions if item["csv_rater_id"] == person), None
            )
            rating = next(
                (
                    item
                    for item in ratings
                    if session
                    and item["session_id"] == session["id"]
                    and item["clip_id"] == clip["id"]
                ),
                None,
            )
            status = "OK" if rating else NOT_COLLECTED
            if session and clip["id"] not in session["order"]:
                status = "NOT_APPLICABLE"
            row[f"{person}_status"] = status
            row[f"{person}_session_id"] = session["id"] if session else NOT_COLLECTED
            for name, short in zip(DIMENSIONS, ("V", "A", "D")):
                row[f"{person}{short}"] = (
                    rating["normalized"][name] if rating else status
                )
        rows.append(row)
    return columns, rows
