import { useEffect, useRef, useState } from "react";
import type { Draft, Status } from "../api";
import { Card } from "./ui";

type Kind = "text" | "textarea" | "list" | "time" | "number";
const FIELDS: { key: keyof Draft; label: string; kind: Kind; required?: boolean; half?: boolean }[] = [
  { key: "problem_found", label: "Problem found", kind: "textarea" },
  { key: "work_done", label: "Work done", kind: "textarea", required: true },
  { key: "parts_used", label: "Parts used", kind: "list" },
  { key: "parts_to_order", label: "Parts to order", kind: "list" },
  { key: "start_time", label: "Start", kind: "time", required: true, half: true },
  { key: "end_time", label: "End", kind: "time", required: true, half: true },
  { key: "duration_minutes", label: "Duration (min)", kind: "number" },
  { key: "follow_up_action", label: "Follow-up action", kind: "textarea" },
  { key: "customer_signoff", label: "Customer sign-off", kind: "text" },
];

const STATUSES: { value: Status; label: string }[] = [
  { value: "resolved", label: "Resolved" },
  { value: "pending_parts", label: "Pending parts" },
  { value: "needs_revisit", label: "Needs revisit" },
];

const toForm = (d: Draft) =>
  Object.fromEntries(
    FIELDS.map(({ key }) => {
      const v = d[key];
      return [key, Array.isArray(v) ? v.join(", ") : v == null ? "" : String(v)];
    }),
  ) as Record<string, string>;

interface Props {
  draft: Draft;
  editable: boolean;
  saving: boolean;
  highlight: Set<string>;
  onSave: (changes: Record<string, unknown>) => void;
}

/** The report entry. Each field saves on blur; the backend re-runs every check after a save. */
export function ReportForm({ draft, editable, saving, highlight, onSave }: Props) {
  const [values, setValues] = useState(() => toForm(draft));
  const original = toForm(draft);
  const server = useRef(original);
  // A save's response must not wipe what is being typed in another field: only take the fields the server changed.
  useEffect(() => {
    const next = toForm(draft);
    setValues((v) => Object.fromEntries(Object.keys(next).map((k) => [k, next[k] !== server.current[k] ? next[k] : v[k]])));
    server.current = next;
  }, [JSON.stringify(draft)]);

  const save = (key: string) => {
    if (values[key] !== original[key]) onSave({ [key]: values[key] });
  };
  const ring = (key: string) => (highlight.has(key) ? "ring-2 ring-caution ring-offset-2 ring-offset-card rounded-md" : "");

  return (
    <Card title="Service report" aside={(saving || !editable) && <span className="font-mono text-[11px] text-muted">{saving ? "saving…" : "read-only"}</span>}>
      <div className="grid grid-cols-2 gap-x-3 gap-y-4">
        <fieldset className={`col-span-2 ${ring("status")}`}>
          <legend className="field-label mb-1.5">
            Status <span className="text-signal-deep">*</span>
          </legend>
          <div className="grid grid-cols-3 gap-1.5">
            {STATUSES.map((s) => (
              <button
                key={s.value}
                type="button"
                disabled={!editable}
                onClick={() => draft.status !== s.value && onSave({ status: s.value })}
                aria-pressed={draft.status === s.value}
                className={`min-h-14 rounded-md border-[1.5px] px-1 font-display text-[15px] font-semibold uppercase leading-tight tracking-wide transition disabled:cursor-default ${
                  draft.status === s.value ? "border-ink bg-ink text-paper" : "border-line bg-white text-ink-soft enabled:hover:border-ink"
                }`}
              >
                {s.label}
              </button>
            ))}
          </div>
        </fieldset>

        {FIELDS.map(({ key, label, kind, required, half }) => {
          const common = {
            id: key,
            value: values[key],
            disabled: !editable,
            onChange: (e: { target: { value: string } }) => setValues((v) => ({ ...v, [key]: e.target.value })),
            onBlur: () => save(key),
            className: "field-input",
          };
          return (
            <div key={key} className={`${half ? "col-span-1" : "col-span-2"} ${ring(key)}`}>
              <label htmlFor={key} className="field-label mb-1.5 block">
                {label} {required && <span className="text-signal-deep">*</span>}
              </label>
              {kind === "textarea" ? (
                <textarea {...common} rows={2} className="field-input resize-y leading-snug [field-sizing:content]" />
              ) : (
                <input
                  {...common}
                  type={kind === "time" ? "time" : kind === "number" ? "number" : "text"}
                  inputMode={kind === "number" ? "numeric" : undefined}
                  placeholder={kind === "list" ? "comma separated" : undefined}
                />
              )}
            </div>
          );
        })}
      </div>
    </Card>
  );
}
