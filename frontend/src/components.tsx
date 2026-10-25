import type { ReactNode } from "react";
import type { Scale } from "./types";

export function Field({
  label,
  children,
  hint,
}: {
  label: string;
  children: ReactNode;
  hint?: string;
}) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  );
}

export function ScaleFields({
  value,
  onChange,
}: {
  value: Scale;
  onChange: (scale: Scale) => void;
}) {
  return (
    <div className="fields three">
      {(["minimum", "maximum", "step"] as const).map((key) => (
        <Field key={key} label={key[0].toUpperCase() + key.slice(1)}>
          <input
            type="number"
            required
            step="any"
            value={value[key]}
            onChange={(event) =>
              onChange({ ...value, [key]: Number(event.target.value) })
            }
          />
        </Field>
      ))}
    </div>
  );
}

export function Downloads({ files }: { files: string[] }) {
  if (!files.length) return null;
  return (
    <ul className="downloads">
      {files.map((file) => (
        <li key={file}>
          <a href={`/api/files/${file}`} download>
            {file.split("/").at(-1)}
          </a>
          <small>{file}</small>
        </li>
      ))}
    </ul>
  );
}

export function number(value: number | null | undefined) {
  return value == null ? "—" : value.toFixed(3);
}
