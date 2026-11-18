import { useEffect, useState } from "react";
import { api, message } from "./api";
import { EditableName, Field } from "./components";
import {
  dimensions,
  type Analysis,
  type Catalog,
  type Experiment,
  type Clip,
  type Row,
  type VAD,
} from "./types";
import {
  VadChart,
  Marker,
  score,
  seriesColor,
  type ChartSeries,
} from "./VadChart";

const models = [
  ["wav2vec2", "AudEERING"],
  ["wavlm", "Odyssey"],
  ["whisper", "Whisper"],
] as const;
const annotatorColors = ["#176e69", "#963b58", "#775219"];

function modelKey(label: string) {
  const name = label.toLowerCase();
  if (name.includes("audeering") || name.includes("wav2vec2"))
    return "wav2vec2";
  if (name.includes("odyssey") || name.includes("wavlm")) return "wavlm";
  if (name.includes("whisper")) return "whisper";
  return label;
}

function modelName(label: string) {
  return models.find(([key]) => key === modelKey(label))?.[1] || label;
}

function initialExperiment(experiments: Experiment[]) {
  return (
    experiments.find((experiment) => experiment.status === "open")?.id ||
    [...experiments].sort((left, right) =>
      (right.closed_at || right.created_at || "").localeCompare(
        left.closed_at || left.created_at || "",
      ),
    )[0]?.id ||
    ""
  );
}

function clipName(clip: Clip) {
  return clip.name || clip.source_id.split(/[\\/]/).at(-1) || clip.source_id;
}

function mean(rows: Row[]): VAD | null {
  if (!rows.length) return null;
  return Object.fromEntries(
    dimensions.map((dimension) => {
      const values = rows
        .map((row) => row[dimension])
        .filter(Number.isFinite);
      return [
        dimension,
        values.length
          ? values.reduce((sum, value) => sum + value, 0) / values.length
          : Number.NaN,
      ];
    }),
  ) as VAD;
}

function ScoreCell({ value }: { value: number | undefined }) {
  return (
    <td>
      {score(value)}
      {value !== undefined && (value < 0 || value > 1) && (
        <small className="score-outside">Outside 0–1</small>
      )}
    </td>
  );
}

const selectionKey = "study.hidden-scores";
const aggregateKeys = ["model-mean", "participant-mean"];
function savedSelections(): Record<string, string[]> {
  try {
    const parsed: unknown = JSON.parse(
      localStorage.getItem(selectionKey) || "{}",
    );
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed))
      return {};
    const entries = Object.entries(parsed).filter(
      (entry): entry is [string, string[]] =>
        Array.isArray(entry[1]) &&
        entry[1].every((item) => typeof item === "string"),
    );
    const selections: Record<string, string[]> = Object.fromEntries(
      entries.filter(([key]) => !key.includes(":")),
    );
    // Older selections belonged to individual clips. Use the first saved
    // clip by ID when an experiment has no shared selection yet.
    for (const [key, hidden] of entries.sort(([left], [right]) =>
      left.localeCompare(right),
    )) {
      const separator = key.indexOf(":");
      if (separator < 0) continue;
      const experiment = key.slice(0, separator);
      if (!Object.hasOwn(selections, experiment)) {
        selections[experiment] = [...new Set([...hidden, ...aggregateKeys])];
      }
    }
    return selections;
  } catch {
    return {};
  }
}

export function Data({
  catalog,
  reload,
}: {
  catalog: Catalog;
  reload: () => Promise<void>;
}) {
  const [experimentId, setExperimentId] = useState(() =>
    initialExperiment(catalog.experiments),
  );
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [selectedClipId, setSelectedClipId] = useState("");
  const [search, setSearch] = useState("");
  const [hiddenScores, setHiddenScores] = useState(savedSelections);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    try {
      localStorage.setItem(selectionKey, JSON.stringify(hiddenScores));
    } catch {
      /* Selections still work for this visit. */
    }
  }, [hiddenScores]);

  useEffect(() => {
    if (
      !catalog.experiments.some((experiment) => experiment.id === experimentId)
    ) {
      setExperimentId(initialExperiment(catalog.experiments));
    }
  }, [catalog.experiments, experimentId]);

  useEffect(() => {
    setSelectedClipId("");
    setSearch("");
  }, [experimentId]);

  useEffect(() => {
    let current = true;
    setError("");
    if (!experimentId) {
      setAnalysis(null);
      return;
    }
    api<Analysis>(`/analysis/${encodeURIComponent(experimentId)}`)
      .then((value) => {
        if (!current) return;
        setAnalysis(value);
      })
      .catch((reason) => {
        if (current) setError(message(reason));
      });
    return () => {
      current = false;
    };
  }, [experimentId, refresh, catalog]);

  const participants = (
    analysis?.available_raters.filter(
      (rater) => rater.kind === "participant",
    ) || []
  ).sort((left, right) =>
    (analysis?.sessions[left.rater]?.csv_rater_id || left.label).localeCompare(
      analysis?.sessions[right.rater]?.csv_rater_id || right.label,
      undefined,
      { numeric: true },
    ),
  );
  function participantName(id: string, fallback: string) {
    const identity = analysis?.sessions[id]?.csv_rater_id;
    if (identity) return identity;
    const person = participants.find((rater) => rater.rater === id);
    const label = person?.label || fallback;
    return participants.filter((rater) => rater.label === label).length > 1
      ? `${label} · ${id.slice(-6)}`
      : label;
  }
  const clips = analysis?.pack.clips || [];
  const visibleClips = clips.filter((clip) =>
    (clipName(clip) + " " + clip.source_id)
      .toLowerCase()
      .includes(search.trim().toLowerCase()),
  );
  const selectedClip =
    visibleClips.find((clip) => clip.id === selectedClipId) || visibleClips[0];
  const clipRows =
    analysis?.rows.filter((row) => row.clip_id === selectedClip?.id) || [];
  const modelRows = clipRows.filter((row) => row.kind === "model");
  const participantRows = clipRows.filter((row) => row.kind === "participant");
  const annotators = [...new Set(
    clips.flatMap((clip) => Object.keys(clip.reference.annotators ?? {})),
  )].sort();
  const reference = selectedClip?.reference;
  const referenceSeries: (ChartSeries & { raw?: VAD })[] = [
    {
      key: "reference",
      kind: "reference",
      label: annotators.length ? "Annotator mean" : "Ground Truth",
      color: "#34443e",
      values: reference?.normalized ?? null,
      raw: reference?.raw,
    },
    ...annotators.map((annotator, index) => {
      const rating = reference?.annotators?.[annotator];
      return {
        key: `annotator-${annotator}`,
        kind: "reference" as const,
        label: `Annotator ${annotator}`,
        color: annotatorColors[index % annotatorColors.length],
        values: rating?.normalized ?? null,
        raw: rating?.raw,
      };
    }),
  ];
  const allSeries: (ChartSeries & { detail?: string })[] = [
    ...referenceSeries,
    {
      key: "model-mean",
      kind: "model",
      label: "Model mean",
      detail: `${modelRows.length} of ${models.length} models`,
      color: "#243f6b",
      values: mean(modelRows),
    },
    ...models.map(([key, label], index) => ({
      key,
      kind: "model" as const,
      label,
      color: seriesColor(index),
      values:
        clipRows.find(
          (row) => row.kind === "model" && modelKey(row.label) === key,
        ) || null,
    })),
    {
      key: "participant-mean",
      kind: "participant",
      label: "Participant mean",
      detail: `${participantRows.length} ${participantRows.length === 1 ? "participant" : "participants"}`,
      color: "#654626",
      values: mean(participantRows),
    },
    ...participants.map((person, index) => ({
      key: person.rater,
      kind: "participant" as const,
      label: participantName(person.rater, person.label),
      color: seriesColor(index + models.length),
      values:
        clipRows.find(
          (row) => row.kind === "participant" && row.rater === person.rater,
        ) || null,
    })),
  ];
  const hidden = hiddenScores[experimentId] || aggregateKeys;
  const series = allSeries.filter((item) => !hidden.includes(item.key));
  function selectScores(next: string[]) {
    setHiddenScores((previous) => ({ ...previous, [experimentId]: next }));
  }
  async function rename(
    kind: "audio" | "packs" | "experiments",
    id: string,
    name: string,
  ) {
    const updated = await api<{ name: string }>(
      `/${kind}/${encodeURIComponent(id)}`,
      "PATCH",
      { name },
    );
    setAnalysis((previous) => {
      if (!previous) return previous;
      if (kind === "experiments")
        return {
          ...previous,
          experiment:
            previous.experiment.id === id
              ? { ...previous.experiment, name: updated.name }
              : previous.experiment,
        };
      return {
        ...previous,
        pack: {
          ...previous.pack,
          ...(kind === "packs" && previous.pack.id === id
            ? { name: updated.name }
            : {}),
          clips: previous.pack.clips.map((clip) =>
            kind === "audio" && clip.id === id
              ? { ...clip, name: updated.name }
              : clip,
          ),
        },
      };
    });
    if (kind === "audio") {
      // Keep the recording visible when its old name was the search term.
      setSelectedClipId(id);
      setSearch("");
    }
    await reload();
  }

  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Data</h1>
          <p>Listen to a recording and compare its collected scores.</p>
        </div>
        {catalog.experiments.length > 0 && (
          <Field label="Experiment">
            <select
              value={experimentId}
              onChange={(event) => setExperimentId(event.target.value)}
            >
              {catalog.experiments.map((experiment) => (
                <option key={experiment.id} value={experiment.id}>
                  {experiment.name} ·{" "}
                  {experiment.status === "open" ? "Open" : "Closed"}
                </option>
              ))}
            </select>
          </Field>
        )}
      </div>
      {!catalog.experiments.length ? (
        <div className="empty-state">
          <h2>No experiments yet</h2>
          <p>Create an experiment in Setup to start collecting data.</p>
          <a href="#setup">Go to Setup</a>
        </div>
      ) : error ? (
        <div className="error" role="alert">
          <p>{error}</p>
          <button
            className="secondary"
            onClick={() => setRefresh((value) => value + 1)}
          >
            Try again
          </button>
        </div>
      ) : !analysis || analysis.experiment.id !== experimentId ? (
        <p role="status" className="empty">
          Loading experiment data…
        </p>
      ) : (
        <>
          <div className="data-experiment-name">
            <h2>
              <EditableName
                key={analysis.experiment.id}
                value={analysis.experiment.name}
                label="Experiment name"
                onSave={(name) =>
                  rename("experiments", analysis.experiment.id, name)
                }
              />
            </h2>
            <span className="status-tag">
              {analysis.experiment.status === "open" ? "Open" : "Closed"}
            </span>
          </div>
          {participants.length > 0 && (
            <details className="participant-details" key={experimentId}>
              <summary>Participants ({participants.length})</summary>
              <div className="table-wrap">
                <table aria-label="Participant demographics">
                  <thead>
                    <tr>
                      <th scope="col">Participant</th>
                      <th scope="col">Age (years)</th>
                      <th scope="col">Sex</th>
                    </tr>
                  </thead>
                  <tbody>
                    {participants.map(({ rater, label }) => {
                      const session = analysis.sessions[rater];
                      return (
                        <tr key={rater}>
                          <th scope="row">{participantName(rater, label)}</th>
                          <td>{session?.age ?? "Not recorded"}</td>
                          <td>{session?.sex ?? "Not recorded"}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </details>
          )}
          <div className="data-layout">
            <aside className="audio-library" aria-label="Audio recordings">
              <div className="section-heading">
                <h2>Audio</h2>
                <span>
                  {clips.length} {clips.length === 1 ? "recording" : "recordings"}
                </span>
              </div>
              <Field label="Find a recording">
                <input
                  type="search"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Search audio titles"
                />
              </Field>
              <ul className="audio-list">
                {visibleClips.map((clip) => {
                  const rows = analysis.rows.filter(
                    (row) => row.clip_id === clip.id,
                  );
                  const humans = rows.filter(
                    (row) => row.kind === "participant",
                  ).length;
                  return (
                    <li key={clip.id}>
                      <button
                        className="audio-list-item"
                        aria-pressed={clip.id === selectedClip?.id}
                        onClick={() => setSelectedClipId(clip.id)}
                      >
                        <strong>{clipName(clip)}</strong>
                        <small>
                          {clip.duration.toFixed(1)} sec · {humans}{" "}
                          {humans === 1 ? "participant" : "participants"}
                        </small>
                      </button>
                    </li>
                  );
                })}
              </ul>
              {!visibleClips.length && (
                <p className="empty">
                  {clips.length
                    ? "No recordings match your search."
                    : "This experiment has no recordings."}
                </p>
              )}
            </aside>
            {selectedClip ? (
              <article className="clip-detail" aria-labelledby="clip-title">
                <div className="clip-heading">
                  <div>
                    <h2 id="clip-title">
                      <EditableName
                        key={selectedClip.id}
                        value={clipName(selectedClip)}
                        label="Audio file name"
                        onSave={(name) => rename("audio", selectedClip.id, name)}
                      />
                    </h2>
                    <p>
                      {selectedClip.duration.toFixed(1)} seconds ·{" "}
                      <EditableName
                        key={analysis.pack.id}
                        value={analysis.pack.name}
                        label="Audio pack name"
                        onSave={(name) => rename("packs", analysis.pack.id, name)}
                      />
                    </p>
                  </div>
                  <audio
                    key={selectedClip.id}
                    controls
                    preload="metadata"
                    src={`/api/audio/${encodeURIComponent(selectedClip.id)}`}
                    aria-label={`Listen to ${clipName(selectedClip)}`}
                  />
                </div>
                <div className="score-comparison">
                  <fieldset className="score-selector plain-fieldset">
                    <legend>Scores</legend>
                    <div className="score-selection-actions">
                      <button
                        className="link-button"
                        onClick={() =>
                          selectScores(
                            hidden.filter(
                              (key) => !allSeries.some((item) => item.key === key),
                            ),
                          )
                        }
                      >
                        Select all
                      </button>
                      <button
                        className="link-button"
                        onClick={() =>
                          selectScores([
                            ...new Set([
                              ...hidden,
                              ...allSeries.map((item) => item.key),
                            ]),
                          ])
                        }
                      >
                        Clear all
                      </button>
                    </div>
                    {allSeries.map((item) => (
                      <label key={item.key} className="score-option">
                        <input
                          type="checkbox"
                          checked={!hidden.includes(item.key)}
                          onChange={(event) =>
                            selectScores(
                              event.target.checked
                                ? hidden.filter((key) => key !== item.key)
                                : [...hidden, item.key],
                            )
                          }
                        />
                        <svg
                          width="20"
                          height="20"
                          viewBox="0 0 20 20"
                          aria-hidden="true"
                        >
                          <Marker
                            kind={item.kind}
                            color={item.color}
                            x={10}
                            y={10}
                          />
                        </svg>
                        <span>
                          {item.label}
                          {item.detail && <small>{item.detail}</small>}
                          {!item.values && <small>Not collected</small>}
                        </span>
                      </label>
                    ))}
                  </fieldset>
                  {series.length ? (
                    <VadChart series={series} />
                  ) : (
                    <p className="empty score-empty" role="status">
                      No scores selected. Choose a score to display it on the
                      graph.
                    </p>
                  )}
                </div>
                <div className="table-wrap score-table">
                  <table>
                    <caption>Normalized scores · rounded to the nearest thousandth</caption>
                    <thead>
                      <tr>
                        <th scope="col">Source</th>
                        {dimensions.map((dimension) => (
                          <th key={dimension} scope="col">
                            {dimension[0].toUpperCase() + dimension.slice(1)}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {series.length === 0 && (
                        <tr>
                          <td colSpan={4}>No scores selected.</td>
                        </tr>
                      )}
                      {series.map(({ key, label, values }) => (
                        <tr key={key}>
                          <th scope="row">{label}</th>
                          {dimensions.map((dimension) => (
                            <ScoreCell
                              key={dimension}
                              value={values?.[dimension]}
                            />
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="chart-caption">
                  Only completed participant sessions are included.
                </p>
                {!participants.length && (
                  <p className="data-status">
                    Participant scores will appear after a session is completed.
                  </p>
                )}
                <details className="individual-scores">
                  <summary>
                    Scores and original values ({referenceSeries.length + clipRows.length})
                  </summary>
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th scope="col">Source</th>
                          <th scope="col">Valence</th>
                          <th scope="col">Arousal</th>
                          <th scope="col">Dominance</th>
                          <th scope="col">Original V / A / D</th>
                        </tr>
                      </thead>
                      <tbody>
                        {referenceSeries.map(({ key, label, raw, values }) => (
                          <tr key={key}>
                            <th scope="row">{label}</th>
                            {dimensions.map((dimension) => (
                              <ScoreCell
                                key={dimension}
                                value={values?.[dimension]}
                              />
                            ))}
                            <td>
                              {dimensions
                                .map((dimension) => score(raw?.[dimension]))
                                .join(" / ")}
                            </td>
                          </tr>
                        ))}
                        {clipRows.map((row) => (
                          <tr key={row.record_id}>
                            <th scope="row">
                              {row.kind === "model"
                                ? modelName(row.label)
                                : participantName(row.rater, row.label)}
                              <small>
                                {row.kind === "model" ? "Model" : "Participant"}
                              </small>
                            </th>
                            {dimensions.map((dimension) => (
                              <ScoreCell key={dimension} value={row[dimension]} />
                            ))}
                            <td>
                              {dimensions
                                .map((dimension) =>
                                  score(row[`raw_${dimension}`]),
                                )
                                .join(" / ")}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              </article>
            ) : (
              <div className="empty-state">
                <p>Select a recording to explore its scores.</p>
              </div>
            )}
          </div>
        </>
      )}
    </>
  );
}
