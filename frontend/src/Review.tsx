import { useEffect, useState } from "react";
import { api, message } from "./api";
import { Downloads, Field, number } from "./components";
import { dimensions, type Analysis, type Catalog } from "./types";

export function Review({ catalog }: { catalog: Catalog }) {
  const [experimentId, setExperimentId] = useState(
    catalog.experiments.at(-1)?.id || "",
  );
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [kind, setKind] = useState("");
  const [rater, setRater] = useState("");
  const [clipId, setClipId] = useState("");
  const [sandbox, setSandbox] = useState(false);
  const [files, setFiles] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [selectedRecord, setSelectedRecord] = useState("");
  const query = new URLSearchParams({
    include_sandbox: String(sandbox),
    kind,
    rater,
    clip_id: clipId,
  }).toString();

  useEffect(() => {
    setError("");
    setAnalysis(null);
    setFiles([]);
    setSelectedRecord("");
    if (!experimentId) return;
    let current = true;
    api<Analysis>(`/analysis/${experimentId}?${query}`)
      .then((result) => {
        if (current) setAnalysis(result);
      })
      .catch((error) => {
        if (current) setError(message(error));
      });
    return () => {
      current = false;
    };
  }, [experimentId, query, refresh]);

  const raters = [
    ...new Map(
      (analysis?.available_raters || []).map((value) => [value.rater, value]),
    ).values(),
  ];
  const selectedClip = analysis?.pack.clips.find((clip) => clip.id === clipId);
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Review ratings</h1>
          <p>
            Compare saved responses and predictions with the reference
            annotations.
          </p>
        </div>
        <button
          className="secondary"
          onClick={() => setRefresh((value) => value + 1)}
        >
          Refresh ratings
        </button>
      </div>
      <div className="filters">
        <Field label="Experiment">
          <select
            value={experimentId}
            onChange={(event) => {
              setExperimentId(event.target.value);
              setRater("");
              setClipId("");
            }}
          >
            <option value="">Select an experiment</option>
            {catalog.experiments.map((experiment) => (
              <option key={experiment.id} value={experiment.id}>
                {experiment.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Source">
          <select
            value={kind}
            onChange={(event) => {
              setKind(event.target.value);
              setRater("");
            }}
          >
            <option value="">Participants and models</option>
            <option value="participant">Participants</option>
            <option value="model">Models</option>
          </select>
        </Field>
        <Field label="Participant / model">
          <select
            value={rater}
            onChange={(event) => setRater(event.target.value)}
          >
            <option value="">All</option>
            {raters
              .filter((value) => !kind || value.kind === kind)
              .map((value) => (
                <option key={value.rater} value={value.rater}>
                  {value.label} · {value.rater.slice(-6)}
                </option>
              ))}
          </select>
        </Field>
        <Field label="Clip">
          <select
            value={clipId}
            onChange={(event) => setClipId(event.target.value)}
          >
            <option value="">All clips</option>
            {analysis?.pack.clips.map((clip) => (
              <option key={clip.id} value={clip.id}>
                {clip.source_id}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <label className="check">
        <input
          type="checkbox"
          checked={sandbox}
          onChange={(event) => setSandbox(event.target.checked)}
        />
        Include sandbox responses (excluded by default)
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!experimentId && (
        <p className="empty">
          Create an experiment in Study setup to review its data.
        </p>
      )}
      {selectedClip && (
        <section className="clip-inspector">
          <div>
            <h2>{selectedClip.source_id}</h2>
            <p>
              Reference V / A / D:{" "}
              {dimensions
                .map((dimension) =>
                  number(selectedClip.reference.normalized[dimension]),
                )
                .join(" / ")}
            </p>
            <small>
              Original reference:{" "}
              {dimensions
                .map((dimension) => selectedClip.reference.raw[dimension])
                .join(" / ")}
            </small>
          </div>
          <audio
            key={selectedClip.id}
            controls
            preload="metadata"
            src={`/api/audio/${selectedClip.id}`}
          />
        </section>
      )}
      {analysis && (
        <>
          <section>
            <div className="section-heading">
              <h2>Aggregate metrics</h2>
              <span>
                {analysis.rows.length} saved ratings / predictions in this
                selection
              </span>
            </div>
            <p>
              MAE and concordance correlation (CCC) use the selected rows on the
              normalized scale. N shows paired clips; “—” means CCC is
              undefined. Each model configuration and participant session is
              reported separately.
            </p>
            {!analysis.metrics.length ? (
              <p className="empty">No ratings match these filters yet.</p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Participant / model</th>
                      <th>Dimension</th>
                      <th>N / clips</th>
                      <th>MAE</th>
                      <th>CCC</th>
                    </tr>
                  </thead>
                  <tbody>
                    {analysis.metrics.map((metric) => (
                      <tr key={`${metric.rater}-${metric.dimension}`}>
                        <td>
                          {metric.label}
                          <small>
                            {metric.kind} · {metric.rater.slice(-6)}
                          </small>
                        </td>
                        <td>{metric.dimension}</td>
                        <td>
                          {metric.n} / {metric.expected}
                        </td>
                        <td>{number(metric.mae)}</td>
                        <td>{number(metric.ccc)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
          <section>
            <h2>Individual records</h2>
            <p>
              Each score shows the normalized rating followed by its reference.
              Select a clip above to listen; inspect a record to see its
              original values.
            </p>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Clip</th>
                    <th>Participant / model</th>
                    <th>Valence / ref.</th>
                    <th>Arousal / ref.</th>
                    <th>Dominance / ref.</th>
                    <th>Record</th>
                  </tr>
                </thead>
                <tbody>
                  {analysis.rows.map((row) => (
                    <tr key={row.record_id}>
                      <td>
                        <button
                          className="link-button"
                          onClick={() => setClipId(row.clip_id)}
                        >
                          {row.source_id}
                        </button>
                      </td>
                      <td>
                        {row.label}
                        {row.sandbox && <small>Sandbox</small>}
                      </td>
                      <td>
                        {number(row.valence)} / {number(row.reference_valence)}
                      </td>
                      <td>
                        {number(row.arousal)} / {number(row.reference_arousal)}
                      </td>
                      <td>
                        {number(row.dominance)} /{" "}
                        {number(row.reference_dominance)}
                      </td>
                      <td>
                        <button
                          className="secondary"
                          onClick={() => setSelectedRecord(row.record_id)}
                        >
                          Inspect
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {selectedRecord && (
              <details open>
                <summary>Record {selectedRecord}</summary>
                <pre>
                  {JSON.stringify(
                    analysis.rows.find(
                      (row) => row.record_id === selectedRecord,
                    ),
                    null,
                    2,
                  )}
                </pre>
              </details>
            )}
          </section>
          <section>
            <h2>Save results</h2>
            <p>
              Export this selection as CSV tables, a JSON analysis record, and
              PNG/PDF comparison figures. A SQLite snapshot captures the
              complete current index.
            </p>
            <div className="actions">
              <button
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  setError("");
                  try {
                    setFiles(
                      (
                        await api<{ files: string[] }>(
                          `/analysis/${experimentId}/export?${query}`,
                          "POST",
                        )
                      ).files,
                    );
                  } catch (error) {
                    setError(message(error));
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                {busy ? "Saving…" : "Export tables and figures"}
              </button>
              <button
                className="secondary"
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  try {
                    setFiles(
                      (await api<{ files: string[] }>("/snapshot", "POST"))
                        .files,
                    );
                  } catch (error) {
                    setError(message(error));
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                Save database snapshot
              </button>
            </div>
            <Downloads files={files} />
          </section>
        </>
      )}
    </>
  );
}
