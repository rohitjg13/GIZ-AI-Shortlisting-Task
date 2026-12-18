import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { State } from "../api";

const icon = (d: ReactNode) => (props: { className?: string }) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round"
    strokeLinejoin="round" aria-hidden className={props.className ?? "size-5"}>
    {d}
  </svg>
);

export const MicIcon = icon(<><rect x="9" y="2.5" width="6" height="12" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3.5" /></>);
export const StopIcon = icon(<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" />);
export const SendIcon = icon(<path d="M4 12 20 4l-6 16-2.5-6.5L4 12Z" />);
export const BackIcon = icon(<path d="M15 5l-7 7 7 7" />);
export const CheckIcon = icon(<path d="M4.5 12.5l5 5L20 7" />);
export const ShieldIcon = icon(<><path d="M12 3 4.5 6v6c0 4.5 3.2 7.8 7.5 9 4.3-1.2 7.5-4.5 7.5-9V6L12 3Z" /><path d="M9 12h6" /></>);
export const PlayIcon = icon(<path d="M7 4.5v15l12-7.5-12-7.5Z" fill="currentColor" />);

type Variant = "primary" | "dark" | "ghost" | "danger";
const VARIANTS: Record<Variant, string> = {
  primary: "bg-signal text-ink border-ink hover:bg-[#ff6d38] active:translate-y-px shadow-[0_3px_0_var(--color-ink)]",
  dark: "bg-ink text-paper border-ink hover:bg-ink-soft active:translate-y-px",
  ghost: "bg-transparent text-ink border-line hover:border-ink",
  danger: "bg-danger text-white border-ink active:translate-y-px shadow-[0_3px_0_var(--color-ink)]",
};

export function Button({ variant = "dark", className = "", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      {...props}
      className={`inline-flex min-h-14 items-center justify-center gap-2 rounded-md border-[1.5px] px-5 font-display text-lg font-semibold uppercase tracking-wider transition disabled:cursor-not-allowed disabled:opacity-40 disabled:shadow-none ${VARIANTS[variant]} ${className}`}
    />
  );
}

export function Card({ title, aside, children, className = "" }: { title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`animate-rise rounded-md border-[1.5px] border-ink bg-card ${className}`}>
      {title && (
        <header className="flex items-center justify-between gap-3 border-b-[1.5px] border-dashed border-line px-4 py-2.5">
          <h2 className="font-display text-sm font-bold uppercase tracking-[0.14em]">{title}</h2>
          {aside}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

const PRIORITY: Record<string, string> = {
  critical: "bg-danger text-white",
  high: "bg-signal text-ink",
  medium: "bg-caution text-ink",
  low: "bg-line text-ink",
};

export function Priority({ level }: { level: string }) {
  return (
    <span className={`rounded-sm px-1.5 py-0.5 font-display text-xs font-bold uppercase tracking-widest ${PRIORITY[level] ?? PRIORITY.low}`}>
      {level}
    </span>
  );
}

/** Renders [REDACTED:kind] markers as black bars. */
export function RedactedText({ text }: { text: string }) {
  return (
    <>
      {text.split(/(\[REDACTED:[a-z_]+\])/g).map((part, i) =>
        part.startsWith("[REDACTED:") ? (
          <span key={i} className="redacted" title="Removed by the secret blocker">
            ████ {part.slice(10, -1).replace(/_/g, " ")}
          </span>
        ) : (
          <span key={i}>{part}</span>
        ),
      )}
    </>
  );
}

const STEPS: { label: string; states: State[] }[] = [
  { label: "Capture", states: ["NEW"] },
  { label: "Extract", states: ["TRANSCRIBED", "EXTRACTED"] },
  { label: "Clarify", states: ["NEEDS_FOLLOWUP"] },
  { label: "Review", states: ["READY_FOR_REVIEW"] },
  { label: "Approve", states: ["APPROVED"] },
  { label: "Synced", states: ["WRITTEN_BACK", "FAILED"] },
];

/** The state machine as a job-ticket progress rail; blocked/failed steps turn red. */
export function StateRail({ state, extracted }: { state: State; extracted: boolean }) {
  const blocked = state === "SECRET_BLOCKED" || state === "FAILED";
  const current =
    state === "SECRET_BLOCKED" ? (extracted ? 3 : 1) : STEPS.findIndex((s) => s.states.includes(state));
  return (
    <div className="animate-rise">
      <ol className="grid grid-cols-6 gap-1">
        {STEPS.map((step, i) => {
          const done = i < current || state === "WRITTEN_BACK";
          const active = i === current;
          const color = active && blocked ? "bg-danger" : done ? "bg-ink" : active ? "bg-signal" : "bg-line";
          return (
            <li key={step.label} className="flex flex-col gap-1">
              <span className={`h-2 rounded-full ${color} ${active && !blocked && state !== "WRITTEN_BACK" ? "animate-pulse" : ""}`} />
              <span className={`truncate font-display text-[11px] font-semibold uppercase tracking-wider ${active ? "text-ink" : "text-muted"}`}>
                {step.label}
              </span>
            </li>
          );
        })}
      </ol>
      <p className="mt-1 font-mono text-[11px] text-muted">
        state: <span className={blocked ? "font-semibold text-danger" : "text-ink"}>{state}</span>
      </p>
    </div>
  );
}

export function formatWindow(start: string, end: string) {
  const s = new Date(start);
  const e = new Date(end);
  const tz = "Europe/Berlin"; // tickets are scheduled in site-local time
  const day = s.toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short", timeZone: tz });
  const t = (d: Date) => d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: tz });
  return `${day} · ${t(s)}–${t(e)}`;
}
