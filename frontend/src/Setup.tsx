import { Fragment, useEffect, useRef, useState } from "react";
import { api, message } from "./api";
import { EditableName, Field, ScaleFields, number } from "./components";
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
const defaultInstructions =
  "Listen to each complete clip. Then rate the emotion expressed by the speaker on all three scales.";
const emptyParticipant = { name: "", age: "", sex: "" };

function DeleteConfirmation({
  kind,
  name,
  description,
  busy,
  deleting,
  onDelete,
  onCancel,
}: {
  kind: "experiment" | "pack";
  name: string;
  description: string;
  busy: boolean;
  deleting: boolean;
  onDelete: () => void;
  onCancel: () => void;
}) {
  return (
    <div
      className="confirmation"
      role="group"
      aria-label={`Delete ${name} confirmation`}
    >
      <p>
        Delete {name}? {description}
      </p>
      <div className="actions">
        <button className="danger" disabled={busy} onClick={onDelete}>
          {deleting ? "Deleting…" : `Delete ${kind}`}
        </button>
        <button className="secondary" disabled={busy} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}

function Protocol({ experiment }: { experiment: Experiment }) {
  return (
    <>
      <dl className="protocol-summary">
        <div>
          <dt>Rating scale</dt>
          <dd>
            {experiment.scale.minimum}–{experiment.scale.maximum}
          </dd>
        </div>
        <div>
          <dt>Clip order</dt>
          <dd>
            {experiment.order === "random"
              ? "Random per participant"
              : "Pack order"}
          </dd>
        </div>
        <div>
          <dt>VAD input order</dt>
          <dd>
            {experiment.input_order === "random"
              ? "Random per participant"
              : experiment.input_order === "fixed"
                ? "Valence → Arousal → Dominance"
                : "Counterbalanced per participant"}
          </dd>
        </div>
        <div>
          <dt>Listens per clip</dt>
          <dd>{experiment.max_plays}</dd>
        </div>
      </dl>
      <details className="secondary-details">
        <summary>Participant instructions</summary>
        <p className="instructions">{experiment.instructions}</p>
      </details>
    </>
  );
}

function ClipList({
  pack,
  selected,
  selectedElsewhere,
  onSelect,
  onRename,
  disabled,
}: {
  pack: PackDetail;
  selected?: string[];
  selectedElsewhere?: Set<string>;
  onSelect?: (id: string, checked: boolean) => void;
  onRename: (id: string, name: string) => Promise<void>;
  disabled: boolean;
}) {
  const showBeeps = pack.clips.some((clip) => clip.contains_beep !== undefined);
  return (
    <div className="table-wrap">
      <table>
        <caption className="sr-only">
          Clips in {pack.name}.
          {!pack.non_speech && " Reference scores use the 0–1 scale."}
        </caption>
        <thead>
          <tr>
            {onSelect && <th scope="col">Include</th>}
            <th scope="col">Audio file</th>
            <th scope="col">Length</th>
            {showBeeps && <th scope="col">Beep</th>}
            {!pack.non_speech && <th scope="col">Reference V / A / D</th>}
            <th scope="col">Listen</th>
          </tr>
        </thead>
        <tbody>
          {pack.clips.map((clip) => (
            <tr key={clip.id}>
              {onSelect && (
                <td>
                  <input
                    type="checkbox"
                    disabled={disabled || selectedElsewhere?.has(clip.id)}
                    title={selectedElsewhere?.has(clip.id) ? "Selected from another pack" : undefined}
                    aria-label={`Include ${clip.name || clip.source_id}`}
                    checked={selected?.includes(clip.id) ?? false}
                    onChange={(event) =>
                      onSelect(clip.id, event.target.checked)
                    }
                  />
                </td>
              )}
              <th scope="row">
                <EditableName
                  value={clip.name || clip.source_id}
                  label="Audio file name"
                  disabled={disabled}
                  onSave={(name) => onRename(clip.id, name)}
                />
              </th>
              <td>{clip.duration.toFixed(1)} s</td>
              {showBeeps && (
                <td>
                  {clip.contains_beep === undefined ? "—" : clip.contains_beep ? "Yes" : "No"}
                </td>
              )}
              {!pack.non_speech && (
                <td>
                  {clip.reference && (
                    <>
                      {number(clip.reference.normalized.valence)} /{" "}
                      {number(clip.reference.normalized.arousal)} /{" "}
                      {number(clip.reference.normalized.dominance)}
                    </>
                  )}
                </td>
              )}
              <td>
                <audio
                  controls
                  preload="none"
                  aria-label={`Listen to ${clip.name || clip.source_id}`}
                  src={`/api/audio/${clip.id}`}
                  onPlay={(event) => {
                    const current = event.currentTarget;
                    document.querySelectorAll("audio").forEach((audio) => {
                      if (audio !== current) audio.pause();
                    });
                  }}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Setup({
  catalog,
  reload,
  onStart,
}: {
  catalog: Catalog;
  reload: () => Promise<void>;
  onStart: (session: SessionView) => void;
}) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [pollError, setPollError] = useState("");
  const [participant, setParticipant] = useState(emptyParticipant);
  const [closing, setClosing] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<{
    kind: "experiment" | "pack";
    id: string;
  } | null>(null);
  const [experimentName, setExperimentName] = useState(
    `Experiment ${catalog.experiments.length + 1}`,
  );
  const [packId, setPackId] = useState("");
  const [instructions, setInstructions] = useState(defaultInstructions);
  const [scale, setScale] = useState<Scale>({
    minimum: 1,
    maximum: 7,
    step: 1,
  });
  const [order, setOrder] = useState<"random" | "fixed">("random");
  const [inputOrder, setInputOrder] = useState<"random" | "fixed">("fixed");
  const [maxPlays, setMaxPlays] = useState(1);
  const [creatingPack, setCreatingPack] = useState(false);
  const [packMethod, setPackMethod] = useState<"import" | "selection" | "bundled">(
    "import",
  );
  const [nonSpeech, setNonSpeech] = useState(false);
  const csvTemplate = nonSpeech
    ? "clip_id,path,contains_beep\ntone,tone.wav,true\nsilence,silence.wav,false\n"
    : template;
  const [name, setName] = useState(`Audio Pack ${catalog.packs.length + 1}`);
  const [dataset, setDataset] = useState("MSP-Podcast · Test1");
  const [sourceRoot, setSourceRoot] = useState("");
  const [archive, setArchive] = useState("");
  const [csv, setCsv] = useState("");
  const [referenceScale, setReferenceScale] = useState<Scale>({
    minimum: 1,
    maximum: 7,
    step: 1,
  });
  const [notes, setNotes] = useState("");
  const [selectionPack, setSelectionPack] = useState<PackDetail | null>(null);
  const [selections, setSelections] = useState<Record<string, string[]>>({});
  const sources = Object.entries(selections)
    .filter(([, clipIds]) => clipIds.length)
    .map(([packId, clipIds]) => ({ pack_id: packId, clip_ids: clipIds }));
  const selected = selectionPack ? selections[selectionPack.id] ?? [] : [];
  const selectedElsewhere = new Set(
    sources
      .filter((source) => source.pack_id !== selectionPack?.id)
      .flatMap((source) => source.clip_ids),
  );
  const selectionCount = sources.reduce((total, source) => total + source.clip_ids.length, 0);
  const [inspectedPack, setInspectedPack] = useState<PackDetail | null>(null);
  const inspectedPackId = inspectedPack?.id;
  const selectionPackId = creatingPack && packMethod === "selection"
    ? selectionPack?.id
    : undefined;
  const experimentForm = useRef<HTMLFormElement>(null);
  const packCreator = useRef<HTMLDivElement>(null);
  const reloadRef = useRef(reload);
  reloadRef.current = reload;

  const openExperiment = catalog.experiments.find(
    (experiment) => experiment.status === "open",
  );
  const closedExperiments = catalog.experiments.filter(
    (experiment) => experiment.status === "closed",
  );
  const readyPacks = catalog.packs.filter(
    (pack) => pack.preparation?.status === "ready",
  );
  const selectedPackId = readyPacks.some((pack) => pack.id === packId)
    ? packId
    : readyPacks[0]?.id || "";
  const selectedExperimentPack = readyPacks.find(
    (pack) => pack.id === selectedPackId,
  );
  const experimentPack = catalog.packs.find(
    (pack) => pack.id === openExperiment?.pack_id,
  );
  const sessions = catalog.sessions.filter(
    (session) => session.experiment_id === openExperiment?.id,
  );
  const completeCount = sessions.filter(
    (session) => session.completed_at,
  ).length;
  const unfinished = sessions.find((session) => !session.completed_at);
  const participantNames = [
    ...new Set(sessions.map((session) => session.participant)),
  ];
  const participantName = participant.name.trim();
  const hasRun = participantNames.some(
    (name) =>
      name.toLocaleLowerCase() === participantName.toLocaleLowerCase(),
  );
  const preparing = catalog.packs.some(
    (pack) => pack.preparation?.status === "processing",
  );

  useEffect(() => {
    if (!preparing) return;
    let active = true;
    let inFlight = false;
    const timer = window.setInterval(async () => {
      if (inFlight) return;
      inFlight = true;
      try {
        await reloadRef.current();
        if (active) setPollError("");
      } catch (error) {
        if (active)
          setPollError(`Progress could not refresh. ${message(error)}`);
      } finally {
        inFlight = false;
      }
    }, 2000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [preparing]);

  useEffect(() => {
    const ids = [...new Set([inspectedPackId, selectionPackId])].filter(
      (id): id is string => !!id,
    );
    if (!ids.length) return;
    let cancelled = false;
    for (const id of ids) {
      void api<PackDetail>(`/packs/${encodeURIComponent(id)}`)
        .then((pack) => {
          if (cancelled) return;
          setInspectedPack((current) =>
            current?.id === id ? pack : current,
          );
          setSelectionPack((current) =>
            current?.id === id ? pack : current,
          );
        })
        .catch((problem) => {
          if (!cancelled)
            setError(`Audio Pack details could not refresh. ${message(problem)}`);
        });
    }
    return () => {
      cancelled = true;
    };
  }, [catalog, inspectedPackId, selectionPackId]);

  async function perform(
    key: string,
    action: () => Promise<void>,
    refresh = true,
  ) {
    setBusy(key);
    setError("");
    setNotice("");
    try {
      await action();
      if (refresh) await reload();
    } catch (error) {
      setError(message(error));
      if (key === "session") {
        try {
          await reload();
        } catch (refreshError) {
          setError(
            `${message(error)} The session status could not be checked. Reload the app before trying again. ${message(refreshError)}`,
          );
        }
      }
    } finally {
      setBusy("");
    }
  }

  async function rename(
    kind: "packs" | "experiments" | "audio",
    id: string,
    name: string,
  ) {
    setBusy(`rename-${kind}-${id}`);
    setError("");
    setNotice("");
    try {
      const updated = await api<{ name: string }>(
        `/${kind}/${encodeURIComponent(id)}`,
        "PATCH",
        { name },
      );
      const updatePack = (pack: PackDetail | null): PackDetail | null => {
        if (!pack) return pack;
        if (kind === "packs" && pack.id === id)
          return { ...pack, name: updated.name };
        if (kind === "audio")
          return {
            ...pack,
            clips: pack.clips.map((clip) =>
              clip.id === id ? { ...clip, name: updated.name } : clip,
            ),
          };
        return pack;
      };
      setInspectedPack(updatePack);
      setSelectionPack(updatePack);
      await reload();
    } finally {
      setBusy("");
    }
  }

  function reopenExperiment(experiment: Experiment) {
    if (openExperiment) return;
    void perform(`reopen-${experiment.id}`, async () => {
      await api(
        `/experiments/${encodeURIComponent(experiment.id)}/reopen`,
        "POST",
      );
      setClosing(false);
      setDeleteTarget(null);
      setParticipant(emptyParticipant);
      setNotice(
        `${experiment.name} is open again. Previous runs are preserved, and you can collect new participant responses.`,
      );
    });
  }

  function startPackCreation(
    method: "import" | "selection" = "import",
    pack?: PackDetail,
  ) {
    setPackMethod(method);
    setNonSpeech(pack?.non_speech ?? false);
    setName(`Audio Pack ${catalog.packs.length + 1}`);
    setNotes("");
    setSelectionPack(pack ?? null);
    setSelections(pack ? { [pack.id]: pack.items.map((item) => item.clip_id) } : {});
    setCreatingPack(true);
    window.setTimeout(
      () =>
        packCreator.current?.scrollIntoView({
          behavior: "smooth",
          block: "start",
        }),
      0,
    );
  }

  function copyExperiment(experiment: Experiment) {
    setExperimentName(`${experiment.name} · next`);
    setPackId(experiment.pack_id);
    setInstructions(experiment.instructions);
    setScale({ ...experiment.scale });
    setOrder(experiment.order);
    setInputOrder(experiment.input_order ?? "random");
    setMaxPlays(experiment.max_plays);
    setNotice(
      experiment.input_order
        ? "Settings copied. Review them before opening the next experiment."
        : "Settings copied. The new experiment will use random VAD input order instead of legacy counterbalancing. Review before opening.",
    );
    experimentForm.current?.scrollIntoView({
      behavior: "smooth",
      block: "center",
    });
    experimentForm.current
      ?.querySelector("input")
      ?.focus({ preventScroll: true });
  }

  function deleteExperiment(experiment: Experiment) {
    void perform(`delete-experiment-${experiment.id}`, async () => {
      await api(`/experiments/${experiment.id}`, "DELETE");
      setDeleteTarget(null);
      setClosing(false);
      if (openExperiment?.id === experiment.id) setParticipant(emptyParticipant);
      setNotice(`${experiment.name} and its participant responses were deleted.`);
    });
  }

  function deletePack(pack: Pack) {
    void perform(`delete-pack-${pack.id}`, async () => {
      await api(`/packs/${pack.id}`, "DELETE");
      setDeleteTarget(null);
      if (inspectedPack?.id === pack.id) setInspectedPack(null);
      if (selectionPack?.id === pack.id) setSelectionPack(null);
      setSelections((previous) => {
        const next = { ...previous };
        delete next[pack.id];
        return next;
      });
      if (packId === pack.id) setPackId("");
      setNotice(
        `${pack.name} was deleted. Audio files, reference scores, and model scores were kept.`,
      );
    });
  }

  function downloadTemplate() {
    const url = URL.createObjectURL(new Blob([csvTemplate], { type: "text/csv" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "audio-pack-template.csv";
    anchor.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="setup-page">
      <div className="page-heading">
        <div>
          <h1>Setup</h1>
          <p>
            Prepare your audio, open an experiment, and welcome a participant.
          </p>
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

      <section className="pack-library" aria-labelledby="audio-packs-heading">
        <div className="section-heading">
          <div>
            <h2 id="audio-packs-heading">Audio Packs</h2>
            <p>Create packs for study clips and audio checks.</p>
          </div>
          <button
            className="secondary"
            disabled={!!busy || creatingPack}
            onClick={() => startPackCreation()}
          >
            Create Audio Pack
          </button>
        </div>
        {pollError && (
          <div className="error" role="alert">
            <p>{pollError}</p>
            <button
              className="secondary"
              disabled={!!busy}
              onClick={() =>
                void perform(
                  "refresh",
                  async () => {
                    await reload();
                    setPollError("");
                  },
                  false,
                )
              }
            >
              Refresh progress
            </button>
          </div>
        )}
        {!catalog.packs.length ? (
          <p className="empty">
            No Audio Packs yet. Import your selected recordings and their
            reference ratings.
          </p>
        ) : (
          <div className="table-wrap">
            <table className="pack-table" role="table">
              <thead role="rowgroup">
                <tr role="row">
                  <th scope="col" role="columnheader">
                    Audio Pack
                  </th>
                  <th scope="col" role="columnheader">
                    Clips
                  </th>
                  <th scope="col" role="columnheader">
                    Preparation
                  </th>
                  <th scope="col" role="columnheader">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody role="rowgroup">
                {catalog.packs.map((pack) => {
                  const preparation = pack.preparation;
                  const status = preparation?.status || "unprepared";
                  return (
                    <Fragment key={pack.id}>
                      <tr role="row">
                        <th scope="row" role="rowheader">
                          <EditableName
                            value={pack.name}
                            label="Audio Pack name"
                            disabled={!!busy}
                            onSave={(name) => rename("packs", pack.id, name)}
                          />
                          <small>{pack.dataset}</small>
                        </th>
                        <td className="pack-count" role="cell">
                          {pack.items.length}
                          <span className="pack-count-label">
                            {" "}
                            {pack.items.length === 1 ? "clip" : "clips"}
                          </span>
                        </td>
                        <td className="pack-preparation" role="cell">
                          <span className={`status-tag ${status}`}>
                            {status === "skipped"
                              ? "SER skipped"
                              : status === "ready"
                                ? "Ready"
                                : status === "processing"
                                  ? "Preparing"
                                  : status === "failed"
                                    ? "Needs attention"
                                    : "Not prepared"}
                          </span>
                          {status === "processing" && (
                            <>
                              <small>
                                {preparation.completed} of {preparation.total}{" "}
                                model ratings complete
                              </small>
                              <progress
                                aria-label={`Preparing ${pack.name}`}
                                value={preparation.completed}
                                max={Math.max(1, preparation.total)}
                              />
                            </>
                          )}
                          {status === "failed" && (
                            <small>
                              {preparation.error ||
                                "Some ratings could not be prepared. Retry to finish this pack."}
                            </small>
                          )}
                        </td>
                        <td className="pack-actions" role="cell">
                          <div className="actions">
                            <button
                              className="secondary"
                              disabled={!!busy}
                              aria-expanded={inspectedPack?.id === pack.id}
                              onClick={() => {
                                if (inspectedPack?.id === pack.id)
                                  setInspectedPack(null);
                                else
                                  void perform(
                                    `inspect-${pack.id}`,
                                    async () =>
                                      setInspectedPack(
                                        await api<PackDetail>(
                                          `/packs/${pack.id}`,
                                        ),
                                      ),
                                    false,
                                  );
                              }}
                            >
                              {busy === `inspect-${pack.id}`
                                ? "Loading…"
                                : inspectedPack?.id === pack.id
                                  ? "Hide clips"
                                  : "View clips"}
                            </button>
                            {(status === "failed" || status === "unprepared") && (
                              <button
                                className="secondary"
                                disabled={!!busy}
                                onClick={() =>
                                  void perform(`prepare-${pack.id}`, async () => {
                                    await api(
                                      `/packs/${pack.id}/prepare`,
                                      "POST",
                                    );
                                  })
                                }
                              >
                                {busy === `prepare-${pack.id}`
                                  ? "Starting…"
                                  : status === "failed"
                                    ? "Retry preparation"
                                    : "Prepare pack"}
                              </button>
                            )}
                            <button
                              className="link-button"
                              disabled={!!busy}
                              aria-label={`Delete ${pack.name}`}
                              onClick={() =>
                                setDeleteTarget({ kind: "pack", id: pack.id })
                              }
                            >
                              Delete
                            </button>
                          </div>
                        </td>
                      </tr>
                      {deleteTarget?.kind === "pack" &&
                        deleteTarget.id === pack.id && (
                          <tr className="pack-delete-confirmation" role="row">
                            <td colSpan={4} role="cell">
                              <DeleteConfirmation
                                kind="pack"
                                name={pack.name}
                                description="This removes the pack from Setup. Audio files, reference scores, and model scores are kept. Delete any experiments using this pack first."
                                busy={!!busy}
                                deleting={busy === `delete-pack-${pack.id}`}
                                onDelete={() => deletePack(pack)}
                                onCancel={() => setDeleteTarget(null)}
                              />
                            </td>
                          </tr>
                        )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {inspectedPack && (
          <div className="pack-inspector">
            <div className="section-heading">
              <div>
                <h3>
                  <EditableName
                    key={inspectedPack.id}
                    value={inspectedPack.name}
                    label="Audio Pack name"
                    disabled={!!busy}
                    onSave={(name) => rename("packs", inspectedPack.id, name)}
                  />
                </h3>
                <p>Reference ratings shown on the 0–1 scale.</p>
              </div>
              <button
                className="secondary"
                disabled={!!busy}
                onClick={() => startPackCreation("selection", inspectedPack)}
              >
                Use these clips in a new pack
              </button>
            </div>
            <ClipList
              pack={inspectedPack}
              disabled={!!busy}
              onRename={(id, name) => rename("audio", id, name)}
            />
          </div>
        )}

        {creatingPack && (
          <div ref={packCreator} className="pack-creator">
            <div className="section-heading">
              <h3>Create an Audio Pack</h3>
              <button
                className="link-button"
                disabled={!!busy}
                onClick={() => setCreatingPack(false)}
              >
                Cancel
              </button>
            </div>
            <form
              onSubmit={(event) => {
                event.preventDefault();
                void perform("pack", async () => {
                  const pack =
                    packMethod !== "selection"
                      ? await api<Pack>("/packs/import", "POST", {
                          name: name.trim(),
                          dataset: packMethod === "bundled" ? "Beeps and Nonbeeps" : dataset.trim(),
                          non_speech: nonSpeech,
                          bundled_beeps: packMethod === "bundled",
                          source_root: sourceRoot.trim(),
                          archive_url: archive.trim(),
                          csv,
                          reference_scale: referenceScale,
                          notes,
                        })
                      : await api<Pack>("/packs/selection", "POST", {
                          name: name.trim(),
                          sources,
                          non_speech: nonSpeech,
                          notes,
                        });
                  if (!pack.non_speech) setPackId(pack.id);
                  setCreatingPack(false);
                  setCsv("");
                  setNotice(
                    pack.non_speech
                      ? pack.name + " created. SER preparation skipped."
                      : pack.name + " created. It will be ready to use when preparation finishes.",
                  );
                });
              }}
            >
              <fieldset className="plain-fieldset" disabled={!!busy}>
                <div className="narrow">
                  <Field label="Pack name">
                    <input
                      required
                      maxLength={100}
                      value={name}
                      onChange={(event) => setName(event.target.value)}
                    />
                  </Field>
                  <button
                    className="secondary non-speech-toggle"
                    type="button"
                    aria-pressed={nonSpeech}
                    aria-describedby="non-speech-hint"
                    onClick={() => {
                      if (nonSpeech && packMethod === "bundled") setPackMethod("import");
                      setNonSpeech(!nonSpeech);
                    }}
                  >
                    Non-Speech Audio
                  </button>
                  <p id="non-speech-hint" className="muted">
                    Use for tones, silence, or mixed listening checks. Skips VAD references and SER preparation.
                  </p>
                  <fieldset className="method-switch">
                    <legend>Choose your audio</legend>
                    {nonSpeech && (
                      <label className="check">
                        <input
                          type="radio"
                          name="pack-method"
                          checked={packMethod === "bundled"}
                          onChange={() => {
                            setPackMethod("bundled");
                            if (name === "Audio Pack " + (catalog.packs.length + 1)) {
                              setName("Beeps and Nonbeeps");
                            }
                          }}
                        />
                        Use included Beeps and Nonbeeps
                      </label>
                    )}
                    <label className="check">
                      <input
                        type="radio"
                        name="pack-method"
                        checked={packMethod === "import"}
                        onChange={() => setPackMethod("import")}
                      />
                      Import new audio
                    </label>
                    <label className="check">
                      <input
                        type="radio"
                        name="pack-method"
                        checked={packMethod === "selection"}
                        disabled={!catalog.packs.length}
                        onChange={() => setPackMethod("selection")}
                      />
                      Select existing clips
                    </label>
                  </fieldset>
                </div>
                {packMethod === "import" ? (
                  <div className="narrow">
                    <Field label="Dataset, version, and partition">
                      <input
                        required
                        maxLength={200}
                        value={dataset}
                        onChange={(event) => setDataset(event.target.value)}
                      />
                    </Field>
                    <Field
                      label="Audio folder or download location"
                      hint="Use a local folder or approved base URL for the paths in your CSV."
                    >
                      <input
                        value={sourceRoot}
                        onChange={(event) => setSourceRoot(event.target.value)}
                        placeholder="/path/to/audio or https://…"
                      />
                    </Field>
                    <details className="secondary-details">
                      <summary>Import from a ZIP or TAR download</summary>
                      <Field label="Archive download URL">
                        <input
                          type="url"
                          value={archive}
                          onChange={(event) => setArchive(event.target.value)}
                        />
                      </Field>
                    </details>
                    <Field
                      label={nonSpeech ? "Clip CSV" : "Reference CSV"}
                      hint={
                        nonSpeech
                          ? "Use clip_id and path columns. Optionally add contains_beep (true or false)."
                          : "One row per clip, with clip_id, path, valence, arousal, and dominance columns."
                      }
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
                    <details className="secondary-details">
                      <summary>Paste or inspect CSV contents</summary>
                      <Field label="CSV contents">
                        <textarea
                          rows={6}
                          value={csv}
                          onChange={(event) => setCsv(event.target.value)}
                          placeholder={csvTemplate}
                          spellCheck={false}
                        />
                      </Field>
                    </details>
                    {csv && <p className="muted">CSV loaded.</p>}
                    <button
                      className="link-button"
                      type="button"
                      onClick={downloadTemplate}
                    >
                      Download CSV template
                    </button>
                    {!nonSpeech && (
                      <details className="secondary-details">
                        <summary>
                          Reference annotation scale · {referenceScale.minimum}–
                          {referenceScale.maximum}
                        </summary>
                        <ScaleFields
                          value={referenceScale}
                          onChange={setReferenceScale}
                        />
                      </details>
                    )}
                  </div>
                ) : packMethod === "selection" ? (
                  <>
                    <div className="narrow">
                      <Field
                        label="Browse a source Audio Pack"
                        hint="Switch packs to add more clips to this selection."
                      >
                        <select
                          value={selectionPack?.id || ""}
                          onChange={(event) => {
                            const id = event.target.value;
                            if (!id) {
                              setSelectionPack(null);
                              return;
                            }
                            void perform(
                              "selection",
                              async () => {
                                const pack = await api<PackDetail>(
                                  `/packs/${id}`,
                                );
                                setSelectionPack(pack);
                              },
                              false,
                            );
                          }}
                        >
                          <option value="">Choose a pack</option>
                          {catalog.packs.map((pack) => (
                            <option key={pack.id} value={pack.id}>
                              {pack.name} · {pack.items.length}{" "}
                              {pack.items.length === 1 ? "clip" : "clips"}
                              {!!selections[pack.id]?.length && " · " + selections[pack.id].length + " selected"}
                            </option>
                          ))}
                        </select>
                      </Field>
                      <p className="muted" role="status">
                        {selectionCount} {selectionCount === 1 ? "clip" : "clips"} selected
                        {sources.length > 0 && (
                          <> across {sources.length} {sources.length === 1 ? "pack" : "packs"}</>
                        )}
                      </p>
                    </div>
                    {selectionPack && (
                      <>
                        <h4>
                          <EditableName
                            key={selectionPack.id}
                            value={selectionPack.name}
                            label="Source Audio Pack name"
                            disabled={!!busy}
                            onSave={(name) =>
                              rename("packs", selectionPack.id, name)
                            }
                          />
                        </h4>
                        <div className="selection-toolbar actions">
                          <span>
                            {selected.length} of {selectionPack.clips.length}{" "}
                            {selectionPack.clips.length === 1
                              ? "clip"
                              : "clips"}{" "}
                            selected
                          </span>
                          <button
                            className="link-button"
                            type="button"
                            onClick={() =>
                              setSelections((previous) => ({
                                ...previous,
                                [selectionPack.id]: selectionPack.clips
                                  .filter((clip) => !selectedElsewhere.has(clip.id))
                                  .map((clip) => clip.id),
                              }))
                            }
                          >
                            Select all
                          </button>
                          <button
                            className="link-button"
                            type="button"
                            onClick={() =>
                              setSelections((previous) => ({ ...previous, [selectionPack.id]: [] }))
                            }
                          >
                            Clear this pack
                          </button>
                        </div>
                        <ClipList
                          pack={selectionPack}
                          disabled={!!busy}
                          onRename={(id, name) => rename("audio", id, name)}
                          selected={selected}
                          selectedElsewhere={selectedElsewhere}
                          onSelect={(id, checked) =>
                            setSelections((previous) => {
                              const clips = previous[selectionPack.id] ?? [];
                              return {
                                ...previous,
                                [selectionPack.id]: checked
                                  ? [...clips, id]
                                  : clips.filter((value) => value !== id),
                              };
                            })
                          }
                        />
                      </>
                    )}
                  </>
                ) : null}
                <div className="narrow">
                  <details className="secondary-details">
                    <summary>Add pack notes</summary>
                    <Field label="Selection notes">
                      <textarea
                        rows={2}
                        value={notes}
                        onChange={(event) => setNotes(event.target.value)}
                        placeholder="Selection rationale or reference source"
                      />
                    </Field>
                  </details>
                </div>
                <div className="actions">
                  <button
                    disabled={
                      !name.trim() ||
                      (packMethod === "import" && (!csv.trim() || (!sourceRoot.trim() && !archive.trim()))) ||
                      (packMethod === "selection" && !selectionCount)
                    }
                  >
                    {busy === "pack" ? "Creating pack…" : "Create Audio Pack"}
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => setCreatingPack(false)}
                  >
                    Cancel
                  </button>
                </div>
              </fieldset>
            </form>
          </div>
        )}
      </section>

      {openExperiment ? (
        <section
          className="active-experiment"
          aria-labelledby="open-experiment-heading"
        >
          <div className="section-heading experiment-header">
            <div>
              <h2 id="open-experiment-heading">
                <EditableName
                  value={openExperiment.name}
                  label="Experiment name"
                  disabled={!!busy}
                  onSave={(name) =>
                    rename("experiments", openExperiment.id, name)
                  }
                />
              </h2>
              <p>
                {experimentPack ? (
                  <EditableName
                    value={experimentPack.name}
                    label="Audio Pack name"
                    disabled={!!busy}
                    onSave={(name) => rename("packs", experimentPack.id, name)}
                  />
                ) : (
                  "Audio Pack"
                )} ·{" "}
                {experimentPack?.items.length ?? 0}{" "}
                {experimentPack?.items.length === 1 ? "clip" : "clips"} ·{" "}
                {completeCount} completed {completeCount === 1 ? "run" : "runs"}
              </p>
            </div>
            <span className="status-tag ready">Open</span>
          </div>
          <Protocol experiment={openExperiment} />
          {unfinished && (
            <div className="notice unfinished-attempt" role="status">
              <h3>Unfinished attempt</h3>
              <p>
                {unfinished.participant} has an incomplete run. Discard this
                attempt and its responses before starting a new participant or
                closing the experiment.
              </p>
              <button
                className="secondary"
                disabled={!!busy}
                onClick={() =>
                  void perform("discard", async () => {
                    await api(`/sessions/${unfinished.id}/discard`, "POST");
                    setParticipant(emptyParticipant);
                    setNotice(
                      "The unfinished attempt was discarded. You can start a new participant.",
                    );
                  })
                }
              >
                {busy === "discard" ? "Discarding…" : "Discard attempt"}
              </button>
            </div>
          )}
          <form
            className="launch-form"
            onSubmit={(event) => {
              event.preventDefault();
              if (busy || unfinished || !participantName) return;
              void perform(
                "session",
                async () => {
                  const session = await api<SessionView>("/sessions", "POST", {
                    experiment_id: openExperiment.id,
                    participant: participantName,
                    age: participant.age === "" ? null : Number(participant.age),
                    sex: participant.sex || null,
                  });
                  setParticipant(emptyParticipant);
                  onStart(session);
                },
                false,
              );
            }}
          >
            <div className="inline-form">
              <Field label="Participant name">
                <input
                  required
                  maxLength={80}
                  autoComplete="off"
                  aria-describedby={hasRun ? "participant-name-note" : undefined}
                  disabled={!!busy || !!unfinished}
                  value={participant.name}
                  onChange={(event) =>
                    setParticipant({ ...participant, name: event.target.value })
                  }
                />
              </Field>
              <Field label="Age (years, optional)">
                <input
                  type="number"
                  min={0}
                  step={1}
                  inputMode="numeric"
                  disabled={!!busy || !!unfinished}
                  value={participant.age}
                  onChange={(event) =>
                    setParticipant({ ...participant, age: event.target.value })
                  }
                />
              </Field>
              <Field label="Sex (optional)">
                <select
                  disabled={!!busy || !!unfinished}
                  value={participant.sex}
                  onChange={(event) =>
                    setParticipant({ ...participant, sex: event.target.value })
                  }
                >
                  <option value="">Select</option>
                  <option value="Male">Male</option>
                  <option value="Female">Female</option>
                </select>
              </Field>
              <button disabled={!!busy || !!unfinished || !participantName}>
                {busy === "session"
                  ? "Starting…"
                  : completeCount > 0
                    ? "Run again"
                    : "Start collecting"}
              </button>
            </div>
            {hasRun && (
              <small className="launch-name-note" id="participant-name-note">
                This name already has a run. Check that you have entered the next
                participant’s name.
              </small>
            )}
          </form>
          <div className="form-actions">
            {!closing ? (
              <button
                className="link-button"
                disabled={!!busy || !!unfinished}
                onClick={() => {
                  setDeleteTarget(null);
                  setClosing(true);
                }}
              >
                Close experiment
              </button>
            ) : (
              <div
                className="confirmation"
                role="group"
                aria-label="Close experiment confirmation"
              >
                <p>
                  Close {openExperiment.name}? Its data will remain available,
                  and no new participant runs can be started.
                </p>
                <div className="actions">
                  <button
                    className="danger"
                    disabled={!!busy || !!unfinished}
                    onClick={() =>
                      void perform("close", async () => {
                        await api(
                          `/experiments/${openExperiment.id}/close`,
                          "POST",
                        );
                        setClosing(false);
                        setParticipant(emptyParticipant);
                        setExperimentName(
                          `Experiment ${catalog.experiments.length + 1}`,
                        );
                        setNotice(
                          `${openExperiment.name} is closed. Its results are available in Data.`,
                        );
                      })
                    }
                  >
                    {busy === "close" ? "Closing…" : "Close experiment"}
                  </button>
                  <button
                    className="secondary"
                    disabled={!!busy}
                    onClick={() => setClosing(false)}
                  >
                    Keep open
                  </button>
                </div>
              </div>
            )}
            {deleteTarget?.kind === "experiment" &&
            deleteTarget.id === openExperiment.id ? (
              <DeleteConfirmation
                kind="experiment"
                name={openExperiment.name}
                description="This permanently deletes the experiment, all participant runs, and their responses. Audio files, reference scores, and model scores are kept."
                busy={!!busy}
                deleting={busy === `delete-experiment-${openExperiment.id}`}
                onDelete={() => deleteExperiment(openExperiment)}
                onCancel={() => setDeleteTarget(null)}
              />
            ) : (
              <button
                className="link-button"
                disabled={!!busy}
                onClick={() => {
                  setClosing(false);
                  setDeleteTarget({
                    kind: "experiment",
                    id: openExperiment.id,
                  });
                }}
              >
                Delete experiment
              </button>
            )}
          </div>
        </section>
      ) : (
        <section aria-labelledby="new-experiment-heading">
          <div className="section-heading">
            <div>
              <h2 id="new-experiment-heading">Open an experiment</h2>
              <p>
                Choose a prepared Audio Pack. These settings stay fixed once the
                experiment opens.
              </p>
            </div>
          </div>
          {!readyPacks.length && (
            <p className="empty">
              {preparing
                ? "Your Audio Pack is preparing. You can open an experiment when it is ready."
                : "Create and prepare an Audio Pack above to get started."}
            </p>
          )}
          <form
            ref={experimentForm}
            className="narrow"
            onSubmit={(event) => {
              event.preventDefault();
              void perform("experiment", async () => {
                const experiment = await api<Experiment>(
                  "/experiments",
                  "POST",
                  {
                    name: experimentName.trim(),
                    pack_id: selectedPackId,
                    instructions,
                    scale,
                    order,
                    input_order: inputOrder,
                    max_plays: maxPlays,
                  },
                );
                setParticipant(emptyParticipant);
                setNotice(
                  `${experiment.name} is open. Enter a participant name to begin.`,
                );
              });
            }}
          >
            <fieldset
              disabled={!!busy || !readyPacks.length}
              className="plain-fieldset"
            >
              <div className="fields two">
                <Field label="Experiment name">
                  <input
                    required
                    maxLength={100}
                    value={experimentName}
                    onChange={(event) => setExperimentName(event.target.value)}
                  />
                </Field>
                <Field label="Audio Pack">
                  <select
                    required
                    value={selectedPackId}
                    onChange={(event) => setPackId(event.target.value)}
                  >
                    <option value="">Select a ready pack</option>
                    {readyPacks.map((pack) => (
                      <option key={pack.id} value={pack.id}>
                        {pack.name} · {pack.items.length}{" "}
                        {pack.items.length === 1 ? "clip" : "clips"}
                      </option>
                    ))}
                  </select>
                </Field>
              </div>
              {selectedExperimentPack && (
                <p>
                  Selected pack:{" "}
                  <EditableName
                    key={selectedExperimentPack.id}
                    value={selectedExperimentPack.name}
                    label="Selected Audio Pack name"
                    disabled={!!busy}
                    onSave={(name) =>
                      rename("packs", selectedExperimentPack.id, name)
                    }
                  />
                </p>
              )}
              <p className="protocol-preview">
                {scale.minimum}–{scale.maximum} ratings ·{" "}
                {order === "random" ? "Random clip order" : "Pack order"} ·{" "}
                {inputOrder === "random"
                  ? "Random VAD input order"
                  : "Valence → Arousal → Dominance"} ·{" "}
                {maxPlays === 1
                  ? "One listen per clip"
                  : `${maxPlays} listens per clip`}
              </p>
              <details className="secondary-details">
                <summary>Edit participant instructions and protocol</summary>
                <Field label="Participant instructions">
                  <textarea
                    required
                    rows={3}
                    value={instructions}
                    onChange={(event) => setInstructions(event.target.value)}
                  />
                </Field>
                <fieldset>
                  <legend>Rating scale</legend>
                  <ScaleFields value={scale} onChange={setScale} />
                </fieldset>
                <div className="fields two protocol-orders">
                  <Field label="Clip order">
                    <select
                      value={order}
                      onChange={(event) =>
                        setOrder(event.target.value as "random" | "fixed")
                      }
                    >
                      <option value="random">Random per participant</option>
                      <option value="fixed">Pack order</option>
                    </select>
                  </Field>
                  <Field
                    label="VAD input order"
                    hint="Assigned once per participant and kept for every clip."
                  >
                    <select
                      value={inputOrder}
                      onChange={(event) =>
                        setInputOrder(event.target.value as "random" | "fixed")
                      }
                    >
                      <option value="fixed">Valence → Arousal → Dominance</option>
                      <option value="random">Random per participant</option>
                    </select>
                  </Field>
                </div>
                <div className="fields two">
                  <Field label="Listens per clip">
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
              </details>
              <button disabled={!selectedPackId || !experimentName.trim()}>
                {busy === "experiment" ? "Opening…" : "Open experiment"}
              </button>
            </fieldset>
          </form>
        </section>
      )}

      {closedExperiments.length > 0 && (
        <section
          className="experiment-history"
          aria-labelledby="closed-experiments-heading"
        >
          <h2 id="closed-experiments-heading">Closed experiments</h2>
          {openExperiment && (
            <p id="reopen-experiment-hint" className="muted">
              Close {openExperiment.name} before reopening another experiment.
              Only one experiment can be open at a time.
            </p>
          )}
          {closedExperiments
            .slice()
            .reverse()
            .map((experiment) => {
              const pack = catalog.packs.find(
                (pack) => pack.id === experiment.pack_id,
              );
              const completed = catalog.sessions.filter(
                (session) =>
                  session.experiment_id === experiment.id &&
                  session.completed_at,
              ).length;
              return (
                <div className="closed-experiment" key={experiment.id}>
                  <h3>
                    <EditableName
                      value={experiment.name}
                      label="Experiment name"
                      disabled={!!busy}
                      onSave={(name) => rename("experiments", experiment.id, name)}
                    />
                  </h3>
                  <details>
                    <summary>
                      {completed} completed {completed === 1 ? "run" : "runs"} ·{" "}
                      View protocol and actions
                    </summary>
                    <p>
                      {pack ? (
                        <EditableName
                          value={pack.name}
                          label="Audio Pack name"
                          disabled={!!busy}
                          onSave={(name) => rename("packs", pack.id, name)}
                        />
                      ) : (
                        "Audio Pack"
                      )} · {pack?.items.length ?? 0}{" "}
                      {pack?.items.length === 1 ? "clip" : "clips"}
                    </p>
                    <Protocol experiment={experiment} />
                    <div className="form-actions">
                      <button
                        className="secondary"
                        disabled={!!busy || !!openExperiment}
                        aria-describedby={
                          openExperiment ? "reopen-experiment-hint" : undefined
                        }
                        onClick={() => reopenExperiment(experiment)}
                      >
                        {busy === `reopen-${experiment.id}`
                          ? "Reopening…"
                          : "Reopen experiment"}
                      </button>
                      {!openExperiment && (
                        <button
                          className="secondary"
                          disabled={!!busy}
                          onClick={() => copyExperiment(experiment)}
                        >
                          Copy settings for next experiment
                        </button>
                      )}
                      {deleteTarget?.kind === "experiment" &&
                      deleteTarget.id === experiment.id ? (
                        <DeleteConfirmation
                          kind="experiment"
                          name={experiment.name}
                          description="This permanently deletes the experiment, all participant runs, and their responses. Audio files, reference scores, and model scores are kept."
                          busy={!!busy}
                          deleting={busy === `delete-experiment-${experiment.id}`}
                          onDelete={() => deleteExperiment(experiment)}
                          onCancel={() => setDeleteTarget(null)}
                        />
                      ) : (
                        <button
                          className="link-button"
                          disabled={!!busy}
                          onClick={() =>
                            setDeleteTarget({
                              kind: "experiment",
                              id: experiment.id,
                            })
                          }
                        >
                          Delete experiment
                        </button>
                      )}
                    </div>
                  </details>
                </div>
              );
            })}
        </section>
      )}
    </div>
  );
}
