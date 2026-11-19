import { useId } from "react";
import type { Experiment, OnboardingRole, Pack } from "./types";
import "./experiment-packs.css";

type Role = OnboardingRole | "collection";
export type PackAssignments = Partial<Record<Role, string>>;

const slots: { role: Role; label: string; empty: string }[] = [
  { role: "sound_check", label: "Sound Check", empty: "Needs five or more tone and silence trials, with at least two of each." },
  { role: "speech_check", label: "Speech Check", empty: "Needs a tone, silence, and speech recording with known answers." },
  { role: "valence_1d", label: "Valence 1D", empty: "Needs a demonstration and a practice clip with reference scores." },
  { role: "arousal_1d", label: "Arousal 1D", empty: "Needs a demonstration and a practice clip with reference scores." },
  { role: "dominance_1d", label: "Dominance 1D", empty: "Needs a demonstration and a practice clip with reference scores." },
  { role: "examples", label: "Full Examples", empty: "Needs at least one clip with reference scores." },
  { role: "calibration_3d", label: "Combined 3D Calibration", empty: "Needs three distinct recordings with human reference scores." },
  { role: "collection", label: "Collection", empty: "Needs a prepared speech pack with all three model scores." },
];

function eligible(role: Role, pack: Pack) {
  const { items } = pack;
  if (role === "collection") return !pack.non_speech && pack.preparation?.status === "ready";

  if (role === "sound_check") {
    const tones = items.filter((item) => item.contains_beep === true).length;
    const silences = items.filter((item) => item.contains_beep === false).length;
    return tones + silences === items.length && tones >= 2 && silences >= 2 && items.length >= 5;
  }

  if (role === "speech_check") {
    const classes = new Set(items.map((item) => (
      item.contains_beep === undefined
        ? item.reference_id ? "speech" : undefined
        : item.contains_beep ? "tone" : "silence"
    )));
    return classes.size === 3 && !classes.has(undefined);
  }

  const minimum = role === "examples" ? 1 : role === "calibration_3d" ? 3 : 2;
  return items.length >= minimum && items.every((item) => !!item.reference_id);
}

function SharedRecordings({ packs, assignments }: { packs: Pack[]; assignments: PackAssignments }) {
  const recordings = new Map<string, { names: Set<string>; roles: Set<string> }>();
  for (const { role, label } of slots) {
    const pack = packs.find((pack) => pack.id === assignments[role]);
    for (const item of pack?.items ?? []) {
      const key = item.sha256 || item.clip_id;
      const entry = recordings.get(key) ?? { names: new Set<string>(), roles: new Set<string>() };
      entry.names.add(item.source_id || item.clip_id);
      entry.roles.add(label);
      recordings.set(key, entry);
    }
  }
  const overlaps = Array.from(recordings.values())
    .filter((entry) => entry.roles.size > 1)
    .sort((a, b) => Number(b.roles.has("Collection")) - Number(a.roles.has("Collection")));

  if (!overlaps.length) return null;
  return (
    <details className="pack-overlaps">
      <summary>
        Review {overlaps.length} shared {overlaps.length === 1 ? "recording" : "recordings"}
      </summary>
      <p>You can open the experiment with these assignments.</p>
      <ul>
        {overlaps.map(({ names, roles }) => (
          <li key={[...roles, ...names].join("|")}>
            <strong>{[...names].join(", ")}</strong> · {[...roles].join(", ")}
          </li>
        ))}
      </ul>
    </details>
  );
}

export function ExperimentPackFields({ packs, assignments, onChange }: {
  packs: Pack[];
  assignments: PackAssignments;
  onChange: (role: Role, id: string) => void;
}) {
  const id = useId();
  return (
    <fieldset className="experiment-packs">
      <legend>Audio Packs</legend>
      <div className="fields two">
        {slots.map(({ role, label, empty }) => {
          const options = packs.filter((pack) => eligible(role, pack));
          const selected = options.find((pack) => pack.id === assignments[role]);
          const demoCount = selected && selected.items.length >= 3 ? 2 : 1;
          return (
            <div className="experiment-pack-field" key={role}>
              <label htmlFor={id + role}>{label}</label>
              <select
                id={id + role}
                required
                value={selected?.id ?? ""}
                onChange={(event) => onChange(role, event.target.value)}
                aria-describedby={!options.length ? id + role + "-hint" : undefined}
              >
                <option value="">{options.length ? "Select a pack" : "No eligible pack"}</option>
                {options.map((pack) => (
                  <option key={pack.id} value={pack.id}>
                    {pack.name} · {pack.items.length} {pack.items.length === 1 ? "clip" : "clips"}
                  </option>
                ))}
              </select>
              {!options.length && <small id={id + role + "-hint"}>{empty}</small>}
              {selected && role.endsWith("_1d") && (
                <details>
                  <summary>Worked examples and practice</summary>
                  <p>Worked {demoCount === 1 ? "example" : "examples"} · {selected.items.slice(0, demoCount).map((item) => item.source_id).join(", ")}</p>
                  <p>Practice · {selected.items.slice(demoCount).map((item) => item.source_id).join(", ")}</p>
                </details>
              )}
            </div>
          );
        })}
      </div>
      <SharedRecordings packs={packs} assignments={assignments} />
    </fieldset>
  );
}

export function AssignedExperimentPacks({ experiment, packs }: { experiment: Experiment; packs: Pack[] }) {
  if (!experiment.onboarding_packs) return null;
  const assignments = { ...experiment.onboarding_packs, collection: experiment.pack_id };
  return (
    <details className="secondary-details">
      <summary>Assigned Audio Packs</summary>
      <dl className="assigned-pack-list">
        {slots.map(({ role, label }) => (
          <div key={role}>
            <dt>{label}</dt>
            <dd>{packs.find((pack) => pack.id === assignments[role])?.name ?? assignments[role]}</dd>
          </div>
        ))}
      </dl>
      <SharedRecordings packs={packs} assignments={assignments} />
    </details>
  );
}
