import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { message } from "./api";
import type { Scale } from "./types";

export function EditableName({
  value,
  label,
  disabled = false,
  onSave,
}: {
  value: string;
  label: string;
  disabled?: boolean;
  onSave: (name: string) => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(value);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const button = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const wasEditing = useRef(false);
  const errorId = useId();
  const dirty = draft.trim() !== value;

  useEffect(() => {
    if (editing) input.current?.select();
    else if (wasEditing.current) button.current?.focus();
    wasEditing.current = editing;
  }, [editing]);

  async function save() {
    if (saving || disabled || !dirty) return;
    if (!draft.trim()) {
      setError("Enter a name before saving.");
      input.current?.focus();
      return;
    }
    setSaving(true);
    setError("");
    try {
      await onSave(draft.trim());
      setEditing(false);
    } catch (problem) {
      setError(message(problem));
    } finally {
      setSaving(false);
    }
  }

  return (
    <span className="editable-name">
      {editing ? (
        <>
          <span className="name-editor">
            <input
              ref={input}
              aria-label={label}
              aria-invalid={!!error}
              aria-describedby={error ? errorId : undefined}
              maxLength={200}
              value={draft}
              disabled={saving || disabled}
              onChange={(event) => {
                setDraft(event.target.value);
                setError("");
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  event.stopPropagation();
                  void save();
                } else if (event.key === "Escape" && !saving) {
                  event.preventDefault();
                  event.stopPropagation();
                  setEditing(false);
                }
              }}
            />
            {dirty && (
              <button
                type="button"
                className="name-save"
                disabled={saving || disabled || !draft.trim()}
                onClick={() => void save()}
              >
                {saving ? "Saving…" : "Save"}
              </button>
            )}
            <button
              type="button"
              className="link-button name-cancel"
              disabled={saving}
              onClick={() => setEditing(false)}
            >
              Cancel
            </button>
          </span>
          {error && (
            <span id={errorId} className="name-error" role="alert">
              {error}
            </span>
          )}
        </>
      ) : (
        <button
          ref={button}
          type="button"
          className="name-button"
          title="Click to rename"
          aria-label={`Rename ${label.toLowerCase()}: ${value}`}
          disabled={disabled}
          onClick={() => {
            setDraft(value);
            setError("");
            setEditing(true);
          }}
        >
          {value}
        </button>
      )}
    </span>
  );
}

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
