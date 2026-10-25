import { useState } from "react";
import { api, message } from "./api";
import { Field, ScaleFields, number } from "./components";
import type {
  Catalog,
  Experiment,
  Pack,
  PackDetail,
  Scale,
  SessionView,
} from "./types";

const template =
  "clip_id,path,valence,arousal,dominance\nclip-001,Audios/example.wav,4,4,4\n";

export function Setup({
  catalog,
  reload,
}: {
  catalog: Catalog;
  reload: () => Promise<void>;
}) {
  const [name, setName] = useState(`Audio Pack ${catalog.packs.length + 1}`);
  const [dataset, setDataset] = useState("MSP-Podcast · version TBD · Test1");
  const [sourceRoot, setSourceRoot] = useState("");
  const [archive, setArchive] = useState("");
  const [csv, setCsv] = useState("");
  const [referenceScale, setReferenceScale] = useState<Scale>({
    minimum: 1,
    maximum: 7,
    step: 1,
  });
  const [notes, setNotes] = useState("");
  const [packId, setPackId] = useState("");
  const [detail, setDetail] = useState<PackDetail | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [versionName, setVersionName] = useState("");
  const [experimentName, setExperimentName] = useState(
    `Experiment ${catalog.experiments.length + 1}`,
  );
  const [instructions, setInstructions] = useState(
    "Listen to each complete clip once. Rate the emotion expressed by the speaker on all three scales, then continue.",
  );
  const [scale, setScale] = useState<Scale>({
    minimum: 1,
    maximum: 7,
    step: 1,
  });
  const [order, setOrder] = useState("random");
  const [maxPlays, setMaxPlays] = useState(1);
  const [experimentId, setExperimentId] = useState("");
  const [participant, setParticipant] = useState("");
  const [sandbox, setSandbox] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const activePack = packId || catalog.packs.at(-1)?.id || "";
  const activeExperiment = experimentId || catalog.experiments.at(-1)?.id || "";

  async function perform(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      await reload();
    } catch (error) {
      setError(message(error));
    } finally {
      setBusy(false);
    }
  }
  function templateDownload() {
    const url = URL.createObjectURL(new Blob([template], { type: "text/csv" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "audio-pack-template.csv";
    anchor.click();
    URL.revokeObjectURL(url);
  }
  async function viewPack(id: string) {
    const value = await api<PackDetail>(`/packs/${id}`);
    setDetail(value);
    setSelected(value.items.map((item) => item.clip_id));
  }
  function copyExperiment(value: Experiment) {
    setExperimentName(`${value.name} · revised`);
    setPackId(value.pack_id);
    setInstructions(value.instructions);
    setScale(value.scale);
    setOrder(value.order);
    setMaxPlays(value.max_plays);
    setNotice("Settings copied below. Saving creates a new experiment.");
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Study setup</h1>
          <p>Choose the audio, save a protocol, then collect ratings.</p>
        </div>
      </div>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="notice">
          {notice}
        </p>
      )}
      <div className="setup-columns">
        <section>
          <h2>Import an Audio Pack</h2>
          <p>
            Use approved download links or an existing corpus folder. Only
            selected clips become part of the pack.
          </p>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              void perform(async () => {
                const pack = await api<Pack>("/packs/import", "POST", {
                  name,
                  dataset,
                  source_root: sourceRoot,
                  archive_url: archive,
                  csv,
                  reference_scale: referenceScale,
                  notes,
                });
                setPackId(pack.id);
                setNotice(
                  `${pack.name} saved with ${pack.items.length} clips.`,
                );
              });
            }}
          >
            <Field label="Pack name">
              <input
                required
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            </Field>
            <Field label="Dataset, version, and partition">
              <input
                required
                value={dataset}
                onChange={(event) => setDataset(event.target.value)}
              />
            </Field>
            <Field
              label="Audio folder or base download URL"
              hint="Relative paths in the CSV are resolved beneath this location."
            >
              <input
                value={sourceRoot}
                onChange={(event) => setSourceRoot(event.target.value)}
                placeholder="/path/to/corpus or https://approved-source/"
              />
            </Field>
            <Field
              label="Archive download URL (optional)"
              hint="A direct ZIP or TAR download. The backend reads the selected files from it."
            >
              <input
                type="url"
                value={archive}
                onChange={(event) => setArchive(event.target.value)}
              />
            </Field>
            <Field
              label="Reference CSV"
              hint="Columns: clip_id, path, valence, arousal, dominance. One selected clip per row."
            >
              <input
                type="file"
                accept=".csv,text/csv"
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  if (file)
                    void file
                      .text()
                      .then(setCsv)
                      .catch((error) => setError(message(error)));
                }}
              />
            </Field>
            <textarea
              required
              aria-label="Reference CSV contents"
              rows={5}
              value={csv}
              onChange={(event) => setCsv(event.target.value)}
              placeholder={template}
              spellCheck={false}
            />
            <button
              type="button"
              className="secondary"
              onClick={templateDownload}
            >
              Download CSV template
            </button>
            <h3>Reference annotation scale</h3>
            <ScaleFields value={referenceScale} onChange={setReferenceScale} />
            <Field label="Pack notes">
              <textarea
                rows={2}
                value={notes}
                onChange={(event) => setNotes(event.target.value)}
                placeholder="Selection rationale, reference label source…"
              />
            </Field>
            <button disabled={busy || (!sourceRoot && !archive)}>
              {busy ? "Working…" : "Download / import pack"}
            </button>
          </form>
        </section>
        <div>
          <section>
            <h2>Create an experiment</h2>
            <p>
              Each saved version keeps its Audio Pack and protocol unchanged.
            </p>
            <form
              onSubmit={(event) => {
                event.preventDefault();
                void perform(async () => {
                  const result = await api<Experiment>("/experiments", "POST", {
                    name: experimentName,
                    pack_id: activePack,
                    instructions,
                    scale,
                    order,
                    max_plays: maxPlays,
                  });
                  setExperimentId(result.id);
                  setNotice(`${result.name} saved.`);
                });
              }}
            >
              <Field label="Experiment name">
                <input
                  required
                  value={experimentName}
                  onChange={(event) => setExperimentName(event.target.value)}
                />
              </Field>
              <Field label="Audio Pack">
                <select
                  required
                  value={activePack}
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
              <Field label="Participant instructions">
                <textarea
                  required
                  rows={3}
                  value={instructions}
                  onChange={(event) => setInstructions(event.target.value)}
                />
              </Field>
              <h3>Participant rating scale</h3>
              <ScaleFields value={scale} onChange={setScale} />
              <div className="fields two">
                <Field label="Clip order">
                  <select
                    value={order}
                    onChange={(event) => setOrder(event.target.value)}
                  >
                    <option value="random">Random per participant</option>
                    <option value="fixed">Pack order</option>
                  </select>
                </Field>
                <Field label="Maximum listens per clip">
                  <input
                    type="number"
                    required
                    min={1}
                    max={10}
                    value={maxPlays}
                    onChange={(event) =>
                      setMaxPlays(Number(event.target.value))
                    }
                  />
                </Field>
              </div>
              <button disabled={busy || !activePack}>
                Save new experiment
              </button>
            </form>
          </section>
          <section>
            <h2>Start a participant session</h2>
            <form
              onSubmit={(event) => {
                event.preventDefault();
                void perform(async () => {
                  const session = await api<SessionView>("/sessions", "POST", {
                    experiment_id: activeExperiment,
                    participant,
                    sandbox,
                  });
                  window.location.hash = `session/${session.id}`;
                });
              }}
            >
              <Field label="Experiment">
                <select
                  required
                  value={activeExperiment}
                  onChange={(event) => setExperimentId(event.target.value)}
                >
                  <option value="">Select an experiment</option>
                  {catalog.experiments.map((experiment) => (
                    <option key={experiment.id} value={experiment.id}>
                      {experiment.name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field
                label="Participant code"
                hint="Use a code such as P01; names are unnecessary."
              >
                <input
                  required
                  value={participant}
                  onChange={(event) => setParticipant(event.target.value)}
                  placeholder="P01"
                />
              </Field>
              <label className="check">
                <input
                  type="checkbox"
                  checked={sandbox}
                  onChange={(event) => setSandbox(event.target.checked)}
                />
                Sandbox session · disposable responses
              </label>
              <button disabled={busy || !activeExperiment}>
                {sandbox
                  ? "Open sandbox participant view"
                  : "Begin real participant session"}
              </button>
            </form>
          </section>
        </div>
      </div>
      <section>
        <h2>Saved versions</h2>
        {!catalog.packs.length && (
          <p>No Audio Packs yet. Import your chosen clips above.</p>
        )}
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Audio Pack</th>
                <th>Dataset</th>
                <th>Clips</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {catalog.packs.map((pack) => (
                <tr key={pack.id}>
                  <td>
                    {pack.name}
                    <small>{pack.id}</small>
                  </td>
                  <td>{pack.dataset}</td>
                  <td>{pack.items.length}</td>
                  <td>
                    <button
                      className="secondary"
                      onClick={() => void perform(() => viewPack(pack.id))}
                    >
                      Inspect / select clips
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {catalog.experiments.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Experiment</th>
                  <th>Scale</th>
                  <th>Order</th>
                  <th>Listens</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {catalog.experiments.map((experiment) => (
                  <tr key={experiment.id}>
                    <td>
                      {experiment.name}
                      <small>{experiment.id}</small>
                    </td>
                    <td>
                      {experiment.scale.minimum}–{experiment.scale.maximum}
                    </td>
                    <td>{experiment.order}</td>
                    <td>{experiment.max_plays}</td>
                    <td>
                      <button
                        className="secondary"
                        onClick={() => copyExperiment(experiment)}
                      >
                        Copy settings
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {detail && (
        <section>
          <h2>{detail.name}: clip selection</h2>
          <p>
            Select clips to create another pack without downloading them again.
            The existing pack stays unchanged.
          </p>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Select</th>
                  <th>Clip</th>
                  <th>Seconds</th>
                  <th>Reference V / A / D (0–1)</th>
                  <th>Audio</th>
                </tr>
              </thead>
              <tbody>
                {detail.clips.map((clip) => (
                  <tr key={clip.id}>
                    <td>
                      <input
                        type="checkbox"
                        aria-label={`Select ${clip.source_id}`}
                        checked={selected.includes(clip.id)}
                        onChange={(event) =>
                          setSelected((previous) =>
                            event.target.checked
                              ? [...previous, clip.id]
                              : previous.filter((id) => id !== clip.id),
                          )
                        }
                      />
                    </td>
                    <td>{clip.source_id}</td>
                    <td>{clip.duration.toFixed(1)}</td>
                    <td>
                      {number(clip.reference.normalized.valence)} /{" "}
                      {number(clip.reference.normalized.arousal)} /{" "}
                      {number(clip.reference.normalized.dominance)}
                    </td>
                    <td>
                      <audio
                        controls
                        preload="none"
                        src={`/api/audio/${clip.id}`}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <form
            className="inline-form"
            onSubmit={(event) => {
              event.preventDefault();
              void perform(async () => {
                const pack = await api<Pack>("/packs/selection", "POST", {
                  name: versionName,
                  parent_pack_id: detail.id,
                  clip_ids: selected,
                  notes,
                });
                setPackId(pack.id);
                setNotice(
                  `${pack.name} created with ${pack.items.length} existing clips.`,
                );
              });
            }}
          >
            <Field label="New pack name">
              <input
                required
                value={versionName}
                onChange={(event) => setVersionName(event.target.value)}
              />
            </Field>
            <button disabled={busy || !selected.length}>
              Save selection ({selected.length})
            </button>
          </form>
        </section>
      )}
    </>
  );
}
