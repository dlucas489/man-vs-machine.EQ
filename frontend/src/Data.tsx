import { useEffect, useState } from "react";
import { api, message } from "./api";
import { Field } from "./components";
import {
  dimensions,
  type Analysis,
  type Catalog,
  type Experiment,
  type Row,
  type VAD,
} from "./types";
import { VadChart, score, type ChartSeries } from "./VadChart";

const models = [
  ["wav2vec2", "audEERING"],
  ["wavlm", "Odyssey"],
  ["whisper", "Whisper"],
] as const;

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

function mean(rows: Row[]): VAD | null {
  if (!rows.length) return null;
  return Object.fromEntries(
    dimensions.map((dimension) => [
      dimension,
      rows.reduce((sum, row) => sum + row[dimension], 0) / rows.length,
    ]),
  ) as VAD;
}

function ScoreCell({
  value,
  precise = false,
}: {
  value: number | undefined;
  precise?: boolean;
}) {
  const text =
    value === undefined || !Number.isFinite(value)
      ? "Not collected"
      : precise
        ? String(value)
        : score(value);
  return (
    <td>
      <span title={value === undefined ? undefined : String(value)}>
        {text}
      </span>
      {value !== undefined && (value < 0 || value > 1) && (
        <small className="score-outside">Outside 0–1</small>
      )}
    </td>
  );
}

export function Data({ catalog }: { catalog: Catalog }) {
  const [experimentId, setExperimentId] = useState(() =>
    initialExperiment(catalog.experiments),
  );
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [selectedClipId, setSelectedClipId] = useState("");
  const [search, setSearch] = useState("");
  const [model, setModel] = useState("aggregate");
  const [participant, setParticipant] = useState("aggregate");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    if (
      !catalog.experiments.some((experiment) => experiment.id === experimentId)
    ) {
      setExperimentId(initialExperiment(catalog.experiments));
    }
  }, [catalog.experiments, experimentId]);

  useEffect(() => {
    let current = true;
    setAnalysis(null);
    setError("");
    setSelectedClipId("");
    setSearch("");
    if (!experimentId) {
      setLoading(false);
      return;
    }
    setLoading(true);
    api<Analysis>(`/analysis/${encodeURIComponent(experimentId)}`)
      .then((value) => {
        if (!current) return;
        setAnalysis(value);
        setParticipant((selected) =>
          value.available_raters.some(
            (rater) => rater.kind === "participant" && rater.rater === selected,
          )
            ? selected
            : "aggregate",
        );
      })
      .catch((reason) => {
        if (current) setError(message(reason));
      })
      .finally(() => {
        if (current) setLoading(false);
      });
    return () => {
      current = false;
    };
  }, [experimentId, refresh]);

  const participants =
    analysis?.available_raters.filter(
      (rater) => rater.kind === "participant",
    ) || [];
  function participantName(id: string, fallback: string) {
    const person = participants.find((rater) => rater.rater === id);
    const label = person?.label || fallback;
    return participants.filter((rater) => rater.label === label).length > 1
      ? `${label} · ${id.slice(-6)}`
      : label;
  }
  const clips = analysis?.pack.clips || [];
  const visibleClips = clips.filter((clip) =>
    clip.source_id.toLowerCase().includes(search.trim().toLowerCase()),
  );
  const selectedClip =
    visibleClips.find((clip) => clip.id === selectedClipId) || visibleClips[0];
  const clipRows =
    analysis?.rows.filter((row) => row.clip_id === selectedClip?.id) || [];
  const modelRows = clipRows.filter(
    (row) =>
      row.kind === "model" &&
      (model === "aggregate" || modelKey(row.label) === model),
  );
  const participantRows = clipRows.filter(
    (row) =>
      row.kind === "participant" &&
      (participant === "aggregate" || row.rater === participant),
  );
  const modelLabel =
    model === "aggregate"
      ? `Model mean · ${modelRows.length}/3 models`
      : models.find(([key]) => key === model)?.[1] || model;
  const participantLabel =
    participant === "aggregate"
      ? `Participant mean · ${participantRows.length} ${participantRows.length === 1 ? "participant" : "participants"}`
      : participantName(participant, "Participant");
  const series: ChartSeries[] = [
    {
      key: "reference",
      label: "Ground truth",
      values: selectedClip?.reference.normalized || null,
    },
    { key: "model", label: modelLabel, values: mean(modelRows) },
    {
      key: "participant",
      label: participantLabel,
      values: mean(participantRows),
    },
  ];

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
      ) : loading || !analysis ? (
        <p role="status" className="empty">
          Loading experiment data…
        </p>
      ) : (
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
                placeholder="Search filenames"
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
                      <strong>
                        {clip.source_id.split(/[\\/]/).at(-1) || clip.source_id}
                      </strong>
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
                    {selectedClip.source_id.split(/[\\/]/).at(-1) ||
                      selectedClip.source_id}
                  </h2>
                  <p>
                    {selectedClip.duration.toFixed(1)} seconds ·{" "}
                    {analysis.pack.name}
                  </p>
                </div>
                <audio
                  key={selectedClip.id}
                  controls
                  preload="metadata"
                  src={`/api/audio/${encodeURIComponent(selectedClip.id)}`}
                  aria-label={`Listen to ${selectedClip.source_id}`}
                />
              </div>
              <div className="comparison-controls">
                <Field label="Models">
                  <select
                    value={model}
                    onChange={(event) => setModel(event.target.value)}
                  >
                    <option value="aggregate">All models · mean</option>
                    {models.map(([key, label]) => (
                      <option key={key} value={key}>
                        {label}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Participants">
                  <select
                    value={participant}
                    onChange={(event) => setParticipant(event.target.value)}
                  >
                    <option value="aggregate">All participants · mean</option>
                    {participants.map((person) => (
                      <option key={person.rater} value={person.rater}>
                        {participantName(person.rater, person.label)}
                      </option>
                    ))}
                  </select>
                </Field>
              </div>
              <VadChart series={series} />
              <div className="table-wrap score-table">
                <table>
                  <caption>Normalized scores · rounded to 3 decimals</caption>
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
                Means use the available scores for this recording. Only
                completed participant sessions are included.
              </p>
              {(!modelRows.length || !participantRows.length) && (
                <p className="data-status">
                  {!modelRows.length &&
                    "No scores are available for the selected model. "}
                  {!participantRows.length &&
                    (participants.length
                      ? "No scores are available for the selected participant."
                      : "Participant scores will appear after a session is completed.")}
                </p>
              )}
              <details className="individual-scores">
                <summary>
                  Individual scores and original values ({clipRows.length})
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
                      <tr>
                        <th scope="row">Ground truth</th>
                        {dimensions.map((dimension) => (
                          <ScoreCell
                            key={dimension}
                            value={selectedClip.reference.normalized[dimension]}
                            precise
                          />
                        ))}
                        <td>
                          {dimensions
                            .map((dimension) =>
                              String(selectedClip.reference.raw[dimension]),
                            )
                            .join(" / ")}
                        </td>
                      </tr>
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
                            <ScoreCell
                              key={dimension}
                              value={row[dimension]}
                              precise
                            />
                          ))}
                          <td>
                            {dimensions
                              .map((dimension) =>
                                String(row[`raw_${dimension}`]),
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
      )}
    </>
  );
}
