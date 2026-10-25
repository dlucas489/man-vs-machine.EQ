import { useEffect, useState } from "react";
import { api, message } from "./api";
import { Field } from "./components";
import type { Catalog, Run } from "./types";

export function Models({
  catalog,
  reload,
}: {
  catalog: Catalog;
  reload: () => Promise<void>;
}) {
  const [packId, setPackId] = useState(catalog.packs.at(-1)?.id || "");
  const [models, setModels] = useState(["wav2vec2", "wavlm", "whisper"]);
  const [device, setDevice] = useState("cpu");
  const [run, setRun] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const running = run?.status === "pending" || run?.status === "running";

  useEffect(() => {
    if (!run || !running) return;
    let current = true;
    const timer = window.setInterval(() => {
      api<Run>(`/runs/${run.id}`)
        .then((result) => {
          if (!current) return;
          setRun(result);
          if (result.status !== "running" && result.status !== "pending")
            void reload().catch((error) => setError(message(error)));
        })
        .catch((error) => {
          if (current) setError(message(error));
        });
    }, 2000);
    return () => {
      current = false;
      clearInterval(timer);
    };
  }, [run?.id, running]);

  const pack = catalog.packs.find((pack) => pack.id === run?.pack_id);
  const expected = (pack?.items.length || 0) * (run?.models.length || 0);
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Model predictions</h1>
          <p>Collect model outputs before participant sessions begin.</p>
        </div>
      </div>
      {!catalog.inference.installed && (
        <div className="notice">
          <p>
            Model dependencies are not installed in this environment. The rest
            of the application remains available.
          </p>
          <p>In the activated Python environment, run:</p>
          <code>python -m pip install -e ".[models]"</code>
          <p>
            Then refresh this page. Initial inference downloads the model
            weights.
          </p>
        </div>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <section className="narrow">
        <h2>Run a batch</h2>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            setBusy(true);
            setError("");
            void api<Run>("/runs", "POST", { pack_id: packId, models, device })
              .then(async (result) => {
                setRun(result);
                await reload();
              })
              .catch((error) => setError(message(error)))
              .finally(() => setBusy(false));
          }}
        >
          <Field label="Audio Pack">
            <select
              required
              value={packId}
              onChange={(event) => setPackId(event.target.value)}
            >
              <option value="">Select a pack</option>
              {catalog.packs.map((pack) => (
                <option key={pack.id} value={pack.id}>
                  {pack.name} · {pack.items.length} clips
                </option>
              ))}
            </select>
          </Field>
          <fieldset>
            <legend>Models</legend>
            {Object.entries(catalog.inference.models).map(([name, value]) => (
              <label className="check model-choice" key={name}>
                <input
                  type="checkbox"
                  checked={models.includes(name)}
                  onChange={(event) =>
                    setModels((previous) =>
                      event.target.checked
                        ? [...previous, name]
                        : previous.filter((model) => model !== name),
                    )
                  }
                />
                <span>
                  {name}
                  <small>{value.repository}</small>
                </span>
              </label>
            ))}
          </fieldset>
          <Field label="Compute device">
            <select
              value={device}
              onChange={(event) => setDevice(event.target.value)}
            >
              <option value="cpu">CPU</option>
              <option value="cuda">NVIDIA GPU (CUDA)</option>
              <option value="mps">Apple GPU (MPS)</option>
            </select>
          </Field>
          <p>
            One model loads at a time. Exact matching predictions are reused.
            Complete audio is preserved; Whisper rejects clips outside 3–15
            seconds.
          </p>
          <button
            disabled={
              busy ||
              running ||
              !packId ||
              !models.length ||
              !catalog.inference.installed
            }
          >
            {busy
              ? "Starting…"
              : running
                ? "Batch running…"
                : "Collect selected model outputs"}
          </button>
        </form>
      </section>
      {run && (
        <section aria-live="polite">
          <div className="section-heading">
            <h2>Batch: {run.status.replaceAll("_", " ")}</h2>
            <span>
              {run.results.length} / {expected} predictions available
            </span>
          </div>
          <progress
            value={run.results.length}
            max={expected || 1}
            aria-label="Model collection progress"
          />
          <p>
            {run.results.filter((result) => result.cached).length} reused ·{" "}
            {run.errors.length} errors
          </p>
          {run.errors.length > 0 && (
            <ul className="error-list">
              {run.errors.map((error, index) => (
                <li key={index}>
                  <strong>
                    {error.model} {error.clip_id}
                  </strong>
                  <p>{error.error}</p>
                </li>
              ))}
            </ul>
          )}
          <details>
            <summary>Checkpoint and preprocessing provenance</summary>
            <pre>{JSON.stringify(run.checkpoints, null, 2)}</pre>
          </details>
          <p>
            Starting another batch retries missing predictions while retaining
            successful results.
          </p>
        </section>
      )}
      <section>
        <h2>Saved batches</h2>
        {!catalog.runs.length ? (
          <p>No inference batches yet.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Batch</th>
                  <th>Audio Pack</th>
                  <th>Status</th>
                  <th>Predictions</th>
                  <th>Errors</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {catalog.runs.map((value) => (
                  <tr key={value.id}>
                    <td>{value.id}</td>
                    <td>
                      {
                        catalog.packs.find((pack) => pack.id === value.pack_id)
                          ?.name
                      }
                    </td>
                    <td>{value.status}</td>
                    <td>{value.results.length}</td>
                    <td>{value.errors.length}</td>
                    <td>
                      <button
                        className="secondary"
                        onClick={() =>
                          void api<Run>(`/runs/${value.id}`)
                            .then(setRun)
                            .catch((error) => setError(message(error)))
                        }
                      >
                        Inspect
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
