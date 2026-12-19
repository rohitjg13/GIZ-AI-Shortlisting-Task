import { useEffect, useRef, useState } from "react";
import { api, type AuditEntry, type Session, type Ticket } from "../api";
import { isNetworkError, outbox, type Pending } from "../outbox";
import { Capture } from "./Capture";
import { ChatPanel } from "./ChatPanel";
import { ReportForm } from "./ReportForm";
import { BackIcon, Button, Card, CheckIcon, Priority, RedactedText, ShieldIcon, StateRail, formatWindow } from "./ui";

/** What is running: "model" may call speech-to-text or the LLM (seconds to a minute on local models). */
type Busy = "model" | "saving" | "writing" | "retrying";
type Note = Pick<Pending, "kind" | "blob" | "filename" | "text">;

const send = (sid: string, c: Note) => (c.kind === "audio" ? api.audio(sid, c.blob!, c.filename!) : api.note(sid, c.text!));

export function SessionView({ ticket, onBack }: { ticket: Ticket; onBack: () => void }) {
  const [session, setSession] = useState<Session | null>(null);
  const [busy, setBusy] = useState<Busy | null>(null);
  const queue = useRef(Promise.resolve());
  const [error, setError] = useState<string | null>(null);
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [confirmRedo, setConfirmRedo] = useState(false);
  const [pending, setPending] = useState<Pending[]>([]); // notes saved on the phone while offline
  const flushing = useRef(false);

  useEffect(() => {
    if (!confirmRedo) return;
    const t = setTimeout(() => setConfirmRedo(false), 4000); // second tap must follow soon, or it resets
    return () => clearTimeout(t);
  }, [confirmRedo]);

  useEffect(() => {
    api.newSession(ticket.ticket_id).then(setSession, (e) => setError(e.message));
  }, [ticket.ticket_id]);

  useEffect(() => {
    if (session?.state !== "WRITTEN_BACK" && session?.state !== "FAILED") return;
    api.audit(ticket.ticket_id).then((entries) => setAudit(entries.reverse())); // newest first
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, [session?.state, ticket.ticket_id]);

  // Upload a note saved offline: when the ticket opens and whenever the phone comes back online.
  useEffect(() => {
    if (!session) return;
    const { id, state } = session;
    const flush = async () => {
      const items = await outbox.list(ticket.ticket_id);
      setPending(items);
      if (!items.length || !navigator.onLine || flushing.current || (state !== "NEW" && state !== "TRANSCRIBED")) return;
      flushing.current = true;
      const item = items[0];
      run("model", async () => {
        try {
          const next = await send(id, item);
          await outbox.remove(item.id);
          return next;
        } catch (e) {
          if (!isNetworkError(e)) await outbox.remove(item.id); // the server refused it: retrying will not help
          throw e;
        } finally {
          setPending(await outbox.list(ticket.ticket_id));
          flushing.current = false;
        }
      });
    };
    flush();
    window.addEventListener("online", flush);
    return () => window.removeEventListener("online", flush);
  }, [session?.id, session?.state, ticket.ticket_id]);

  // One request at a time, in click order: a field saved on blur always lands before the Approve tap that blurred it.
  function run(kind: Busy, step: () => Promise<Session | null>) {
    queue.current = queue.current.then(async () => {
      setBusy(kind);
      setError(null);
      try {
        const next = await step();
        if (next) setSession(next);
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setBusy(null);
      }
    });
  }

  if (!session) return <p className="py-10 text-center text-muted">{error ?? "Opening job…"}</p>;

  const sid = session.id;
  const s = session.state;
  const editable = s === "NEEDS_FOLLOWUP" || s === "READY_FOR_REVIEW";
  // A save never locks anything: the queue orders it. Disabling controls during a save would swallow the tap that
  // blurred the field (mousedown starts the save, the button is disabled before the click lands).
  const locked = busy !== null && busy !== "saving";
  const highlight = new Set(session.questions.flatMap((q) => q.fields));
  // Redo = a fresh session for the same ticket. Not once approved: a write may already have reached Dynamics.
  // ponytail: the old session stays in the in-memory store until the backend restarts.
  const canRedo = ["TRANSCRIBED", "EXTRACTED", "NEEDS_FOLLOWUP", "SECRET_BLOCKED", "READY_FOR_REVIEW"].includes(s);
  const redo = () => {
    if (!confirmRedo) return setConfirmRedo(true);
    setConfirmRedo(false);
    run("model", () => api.newSession(ticket.ticket_id));
  };
  // No connection: keep the note on the phone instead of losing it; the effect above uploads it later.
  const capture = (c: Note) => run("model", async () => {
    try {
      if (!navigator.onLine) throw new TypeError("offline");
      return await send(sid, c);
    } catch (e) {
      if (!isNetworkError(e)) throw e;
      await outbox.add({ ...c, ticket_id: ticket.ticket_id });
      setPending(await outbox.list(ticket.ticket_id));
      return null;
    }
  });
  const approveAndSync = () => run("writing", async () => {
    const approved = await api.approve(sid);
    return approved.state === "APPROVED" ? api.writeBack(sid) : approved;
  });

  return (
    <div className="flex flex-col gap-4 pb-28">
      <button onClick={onBack} className="-ml-1 flex min-h-11 items-center gap-1 self-start font-display text-sm font-semibold uppercase tracking-widest text-muted hover:text-ink">
        <BackIcon className="size-5" /> All jobs
      </button>

      <section className="tag animate-rise">
        <div className="flex items-center justify-between px-4 pt-3">
          <span className="font-mono text-sm font-semibold">{ticket.ticket_id}</span>
          <Priority level={ticket.priority} />
        </div>
        <div className="px-4 pb-3">
          <h1 className="font-display text-2xl font-bold leading-tight">{ticket.title}</h1>
          <p className="text-[15px] text-ink-soft">{ticket.customer}</p>
          <p className="mt-2 text-[15px] leading-snug">{ticket.reported_problem}</p>
        </div>
        <dl className="tag-perf grid grid-cols-2 gap-x-3 gap-y-1.5 px-4 py-3 text-sm">
          <dt className="field-label">Device</dt>
          <dd className="text-right font-mono text-[13px]">{ticket.device.model} · {ticket.device.asset_id}</dd>
          <dt className="field-label">Window</dt>
          <dd className="text-right font-mono text-[13px]">{formatWindow(ticket.scheduled_start, ticket.scheduled_end)}</dd>
          <dt className="field-label">Site</dt>
          <dd className="text-right text-[13px]">{ticket.site}</dd>
          <dt className="field-label">Technician</dt>
          <dd className="text-right text-[13px]">{ticket.technician}</dd>
        </dl>
      </section>

      <StateRail state={s} extracted={session.draft !== null} />

      {s === "WRITTEN_BACK" && (
        <section className="animate-rise rounded-md border-[1.5px] border-ink bg-ok-soft p-4">
          <div className="flex items-center gap-2 text-ok">
            <CheckIcon className="size-7" />
            <h2 className="font-display text-2xl font-bold uppercase">Written to Dynamics</h2>
          </div>
          <p className="mt-1 text-[15px]">
            Appointment <span className="font-mono text-[13px]">{session.appointment_id}</span> created and {ticket.ticket_id} updated.
          </p>
        </section>
      )}

      {s === "FAILED" && (
        <section role="alert" className="animate-rise rounded-md border-[1.5px] border-danger bg-danger-soft p-4">
          <h2 className="font-display text-xl font-bold uppercase text-danger">Write-back failed</h2>
          <p className="mt-1 font-mono text-[13px]">{session.error}</p>
          <p className="mt-1 text-sm text-ink-soft">The report is safe. Retrying will not create a duplicate appointment.</p>
        </section>
      )}

      {audit.length > 0 && (
        <Card title="Audit log" aside={<span className="font-mono text-[11px] text-muted">GET /audit</span>}>
          <ol className="flex flex-col gap-3">
            {audit.map((a) => (
              <li key={a.id} className="border-l-[3px] pl-3" style={{ borderColor: a.outcome === "ok" ? "var(--color-ok)" : "var(--color-danger)" }}>
                <p className="font-mono text-[13px] font-semibold">
                  {a.method} {a.path.replace("/api/data/v9.2", "")} · {a.outcome}
                </p>
                <p className="text-sm text-ink-soft">
                  {a.who} · {new Date(a.at).toLocaleString("en-GB")} · {a.fields_changed.length} fields
                </p>
                <p className="truncate font-mono text-[11px] text-muted">sha256 {a.payload_sha256}</p>
              </li>
            ))}
          </ol>
        </Card>
      )}


      {error && (
        <p role="alert" className="animate-rise rounded-md border-[1.5px] border-danger bg-danger-soft px-4 py-3 text-[15px] text-danger">
          {error}
        </p>
      )}

      {pending.length > 0 && (
        <section role="status" className="animate-rise rounded-md border-[1.5px] border-ink bg-caution-soft p-4">
          <h2 className="font-display text-xl font-bold uppercase tracking-wide">Saved on this phone</h2>
          <p className="mt-1 text-[15px] leading-snug">
            {pending[0].kind === "audio" ? "Voice note" : "Typed note"} from{" "}
            {new Date(pending[0].at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}. There is no
            connection, so it uploads by itself when you are back online, even if you close the app and reopen this job.
          </p>
        </section>
      )}

      {(s === "NEW" || s === "TRANSCRIBED") && pending.length === 0 && (
        <Capture
          ticketId={ticket.ticket_id}
          busy={locked}
          onAudio={(blob, filename) => capture({ kind: "audio", blob, filename })}
          onNote={(text) => capture({ kind: "note", text })}
        />
      )}

      {session.transcript && (
        <Card
          title="Transcript"
          aside={canRedo && (
            <button onClick={redo} disabled={locked}
              className={`-my-1.5 min-h-11 rounded-md px-3 font-display text-sm font-semibold uppercase tracking-wider transition disabled:opacity-40 ${
                confirmRedo ? "bg-danger text-white" : "text-ink-soft underline decoration-dotted underline-offset-4 hover:text-ink"}`}>
              {confirmRedo ? "Discard & redo?" : "Redo"}
            </button>
          )}
        >
          <p className="text-[16px] leading-relaxed text-ink-soft">
            <RedactedText text={session.transcript} />
          </p>
        </Card>
      )}

      {s === "SECRET_BLOCKED" && (
        <section role="alert" className="animate-rise overflow-hidden rounded-md border-[1.5px] border-ink bg-card">
          <div className="hazard h-3" />
          <div className="flex flex-col gap-3 p-4">
            <div className="flex items-center gap-2 text-danger">
              <ShieldIcon className="size-6" />
              <h2 className="font-display text-xl font-bold uppercase tracking-wide">Secret blocked</h2>
            </div>
            <p className="text-[15px] leading-snug">
              Nothing is saved or sent while a secret is in the report. The value was removed before it was stored and is not shown anywhere.
              Put credentials in the password vault, not in the service report.
            </p>
            <ul className="flex flex-col gap-1.5">
              {session.findings.map((f, i) => (
                <li key={i} className="flex items-center justify-between gap-2 rounded-md bg-danger-soft px-3 py-2">
                  <span className="font-display text-sm font-semibold uppercase tracking-wider">{f.kind.replace(/_/g, " ")}</span>
                  <span className="font-mono text-xs text-muted">in {f.field.replace(/_/g, " ")}</span>
                </li>
              ))}
            </ul>
            <Button variant="danger" disabled={locked} onClick={() => run("model", () => api.confirmRedaction(sid))}>
              Confirm redaction &amp; continue
            </Button>
          </div>
        </section>
      )}

      {session.chat.length > 0 && (
        <ChatPanel
          session={session}
          busy={locked}
          thinking={busy === "model"}
          onAnswer={(text) => run("model", () => api.answer(sid, text))}
          onAnswerAudio={(blob, name) => run("model", () => api.answerAudio(sid, blob, name))}
        />
      )}

      {session.draft && (
        <ReportForm draft={session.draft} editable={editable && !locked} saving={busy === "saving"}
          highlight={highlight} onSave={(changes) => run("saving", () => api.edit(sid, changes))} />
      )}

      {session.history.length > 0 && (
        <details className="rounded-md border-[1.5px] border-line px-4 py-3">
          <summary className="cursor-pointer font-display text-sm font-semibold uppercase tracking-widest text-muted">
            State history ({session.history.length})
          </summary>
          <ol className="mt-2 flex flex-col gap-1 font-mono text-[12px]">
            {session.history.map((h, i) => (
              <li key={i}>
                {h.from_state} → <b>{h.to_state}</b> <span className="text-muted">{h.reason}</span>
              </li>
            ))}
          </ol>
        </details>
      )}

      {(s === "READY_FOR_REVIEW" || s === "FAILED" || s === "WRITTEN_BACK") && (
        <div className="fixed inset-x-0 bottom-0 z-10 border-t-[1.5px] border-ink bg-paper/95 px-4 pb-[max(1rem,env(safe-area-inset-bottom))] pt-3 backdrop-blur">
          <div className="mx-auto max-w-3xl">
            {s === "READY_FOR_REVIEW" && (
              <Button variant="primary" className="w-full" disabled={locked} onClick={approveAndSync}>
                <CheckIcon /> {busy === "writing" ? "Writing back…" : "Approve & write back"}
              </Button>
            )}
            {s === "FAILED" && (
              <Button variant="danger" className="w-full" disabled={locked} onClick={() => run("retrying", () => api.writeBack(sid))}>
                {busy === "retrying" ? "Retrying…" : "Retry write-back"}
              </Button>
            )}
            {s === "WRITTEN_BACK" && (
              <Button variant="dark" className="w-full" onClick={onBack}>
                Next job
              </Button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
