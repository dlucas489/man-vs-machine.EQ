# One implementation of the comparisons used by the dashboard and exports

import numpy as np
import pandas as pd

from .inference import selected_predictions
from .studies import completed_session
from .config import DATA
from .storage import atomic_csv, identifier, store, timestamp

DIMENSIONS = ("valence", "arousal", "dominance")


def comparison(experiment_id, include_sandbox=False, kind="", rater="", clip_id=""):
    records = store.records()
    experiment = records[("experiments", experiment_id)]
    saved_pack = records[("packs", experiment["pack_id"])]
    items = experiment.get("comparison_items", saved_pack["items"])
    pack = {**saved_pack, "items": items, "clips": [
        {**records[("clips", item["clip_id"])], "source_id": item["source_id"],
         "reference": records[("reference", item["reference_id"])]}
        for item in items
    ]}
    references = {clip["id"]: clip for clip in pack["clips"]}
    completed_sessions = {
        record["id"]: record for (category, _), record in records.items()
        if category == "sessions" and record["experiment_id"] == experiment_id
        and completed_session(record, records)
    }
    rows = []
    ratings = [
        rating for (category, _), rating in records.items()
        if category == "participants" and rating["experiment_id"] == experiment_id
        and rating["clip_id"] in references
        and rating["session_id"] in completed_sessions
    ]
    for rating in ratings:
        rows.append(
            make_row(
                rating,
                references[rating["clip_id"]],
                "participant",
                rating["session_id"],
                rating["participant"],
                False,
            )
        )
    if "comparison_items" in experiment:
        prediction_ids = [prediction_id for item in items
                          for prediction_id in item.get("prediction_ids", {}).values()]
        predictions = [records[("predictions", prediction_id)]
                       for prediction_id in prediction_ids]
    else:
        predictions = list(selected_predictions(saved_pack, records).values())
    for prediction in predictions:
        rows.append(
            make_row(
                prediction,
                references[prediction["clip_id"]],
                "model",
                prediction["fingerprint"],
                prediction["model"],
                False,
            )
        )
    available_raters = list(
        {
            row["rater"]: {key: row[key] for key in ("kind", "rater", "label")}
            for row in rows
        }.values()
    )
    rows = [
        row
        for row in rows
        if (not kind or row["kind"] == kind)
        and (not rater or row["rater"] == rater)
        and (not clip_id or row["clip_id"] == clip_id)
    ]
    fingerprints = {row["rater"] for row in rows if row["kind"] == "model"}
    model_configurations = {
        prediction["fingerprint"]: prediction["configuration"]
        for prediction in predictions
        if prediction["fingerprint"] in fingerprints
    }
    sessions = {
        rater: completed_sessions[rater]
        for rater in {row["rater"] for row in rows if row["kind"] == "participant"}
    }
    metrics = []
    frame = pd.DataFrame(rows)
    if not frame.empty:
        for (kind, rater, label), group in frame.groupby(
            ["kind", "rater", "label"], sort=True
        ):
            for dimension in DIMENSIONS:
                observed = group[dimension].to_numpy(dtype=float)
                reference = group[f"reference_{dimension}"].to_numpy(dtype=float)
                covariance = np.mean(
                    (observed - observed.mean()) * (reference - reference.mean())
                )
                denominator = (
                    observed.var()
                    + reference.var()
                    + (observed.mean() - reference.mean()) ** 2
                )
                ccc = (
                    float(2 * covariance / denominator)
                    if len(group) >= 2 and denominator > 0
                    else None
                )
                metrics.append(
                    {
                        "kind": kind,
                        "rater": rater,
                        "label": label,
                        "dimension": dimension,
                        "n": len(group),
                        "expected": 1 if clip_id else len(references),
                        "mae": float(np.abs(observed - reference).mean()),
                        "ccc": ccc,
                    }
                )
    return {
        "experiment": experiment,
        "pack": pack,
        "rows": rows,
        "metrics": metrics,
        "include_sandbox": include_sandbox,
        "available_raters": available_raters,
        "filters": {"kind": kind, "rater": rater, "clip_id": clip_id},
        "model_configurations": model_configurations,
        "sessions": sessions,
    }


def make_row(record, clip, kind, rater, label, sandbox):
    values = record["normalized"]
    reference = clip["reference"]["normalized"]
    return {
        "kind": kind,
        "rater": rater,
        "label": label,
        "sandbox": sandbox,
        "record_id": record["id"],
        "run_id": record.get("run_id"),
        "outside_unit_interval": record.get("outside_unit_interval", False),
        "clip_id": clip["id"],
        "source_id": clip["source_id"],
        **values,
        **{f"reference_{key}": value for key, value in reference.items()},
        **{f"raw_{key}": value for key, value in record["raw"].items()},
        **{
            f"reference_raw_{key}": value
            for key, value in clip["reference"]["raw"].items()
        },
        "raw_scale_minimum": record.get("scale", {"minimum": 0})["minimum"],
        "raw_scale_maximum": record.get("scale", {"maximum": 1})["maximum"],
        "reference_scale_minimum": clip["reference"]["scale"]["minimum"],
        "reference_scale_maximum": clip["reference"]["scale"]["maximum"],
    }


def export_analysis(
    experiment_id, include_sandbox=False, kind="", rater="", clip_id=""
):
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    result = comparison(experiment_id, include_sandbox, kind, rater, clip_id)
    export_id = identifier("export")
    directory = DATA / "experiments" / "exports" / experiment_id / export_id
    directory.mkdir(parents=True)
    frame = pd.DataFrame(result["rows"])
    frame.to_csv(directory / "ratings.csv", index=False)
    pd.DataFrame(result["metrics"]).to_csv(directory / "metrics.csv", index=False)
    selection = {
        "created_at": timestamp(),
        "experiment_id": experiment_id,
        "pack_id": result["pack"]["id"],
        "include_sandbox": include_sandbox,
        "kind": kind or "ALL",
        "rater": rater or "ALL",
        "clip_id": clip_id or "ALL",
    }
    atomic_csv(directory / "selection.csv", list(selection), [selection])
    fig, axes = plt.subplots(1, 3, figsize=(12, 4), layout="constrained")
    for axis, dimension in zip(axes, DIMENSIONS):
        if not frame.empty:
            for (label, rater), group in frame.groupby(["label", "rater"]):
                axis.scatter(
                    group[f"reference_{dimension}"],
                    group[dimension],
                    label=f"{label} ({rater[-6:]})",
                    alpha=0.65,
                    s=22,
                )
        axis.plot([0, 1], [0, 1], color="black", linewidth=0.8, linestyle="--")
        axis.set(
            title=dimension.title(),
            xlabel="Reference (normalized)",
            ylabel="Rating (normalized)",
        )
        axis.set_aspect("equal", adjustable="datalim")
    handles, labels = axes[0].get_legend_handles_labels()
    if handles:
        fig.legend(handles, labels, loc="outside lower center", ncol=3, fontsize=7)
    fig.savefig(directory / "comparison.png", dpi=180)
    fig.savefig(directory / "comparison.pdf")
    plt.close(fig)
    return {
        "files": [
            path.relative_to(DATA).as_posix() for path in sorted(directory.iterdir())
        ]
    }
