import { useState } from "react";
import type { Session } from "../api";
import { useRecorder } from "../useRecorder";
import { Card, MicIcon, RedactedText, SendIcon, StopIcon } from "./ui";

interface Props {
  session: Session;
  busy: boolean;
  thinking: boolean;
  onAnswer: (text: string) => void;
  onAnswerAudio: (blob: Blob, filename: string) => void;
}

const STATUS_CHIPS = ["Resolved", "Pending parts", "Needs revisit"];

export function ChatPanel({ session, busy, thinking, onAnswer, onAnswerAudio }: Props) {
  const [text, setText] = useState("");
  const [sent, setSent] = useState("");  // shown at once; the stored (redacted) answer replaces it when the model is done
  const rec = useRecorder((blob, name) => {
    setSent("Voice answer");
    onAnswerAudio(blob, name);
  });
  const open = session.state === "NEEDS_FOLLOWUP";
  const pending = session.questions.find((q) => q.id === session.pending_question_id);
  const kindOf = (id: string | null) => session.questions.find((q) => q.id === id)?.kind ?? (id?.startsWith("missing") ? "missing" : "contradiction");

  function send(value = text) {
    if (!value.trim()) return;
    setSent(value);
    onAnswer(value);
    setText("");
  }

  return (
    <Card
      title="Follow-up"
      aside={open && <span className="font-mono text-[11px] text-muted">{session.questions.length} open</span>}
    >
      <ol className="flex flex-col gap-2.5">
        {session.chat.map((m, i) => (
          <li key={i} className={`flex animate-rise ${m.role === "technician" ? "justify-end" : "justify-start"}`}>
            <div
              className={`max-w-[85%] rounded-lg border-[1.5px] px-3 py-2 text-[16px] leading-snug ${
                m.role === "technician"
                  ? "rounded-br-sm border-ink bg-ink text-paper"
                  : "rounded-bl-sm border-ink bg-card"
              }`}
            >
              {m.role === "assistant" && m.question_id && (
                <span className={`mb-0.5 block font-display text-[11px] font-bold uppercase tracking-widest ${kindOf(m.question_id) === "missing" ? "text-signal-deep" : "text-danger"}`}>
                  {kindOf(m.question_id) === "missing" ? "Missing" : "Contradiction"}
                </span>
              )}
              <RedactedText text={m.text} />
            </div>
          </li>
        ))}
        {thinking && (
          <>
            {open && sent && (
              <li className="flex justify-end">
                <div className="max-w-[85%] rounded-lg rounded-br-sm border-[1.5px] border-ink bg-ink px-3 py-2 text-[16px] leading-snug text-paper opacity-60">{sent}</div>
              </li>
            )}
            <li role="status" className="flex animate-rise justify-start">
              <div className="rounded-lg rounded-bl-sm border-[1.5px] border-dashed border-ink bg-card px-3 py-2 text-[16px] text-muted">
                <span className="animate-pulse">Thinking…</span>
              </div>
            </li>
          </>
        )}
      </ol>

      {open && (
        <div className="mt-4 flex flex-col gap-2">
          {pending?.fields.includes("status") && (
            <div className="flex flex-wrap gap-2">
              {STATUS_CHIPS.map((c) => (
                <button key={c} disabled={busy} onClick={() => send(c)}
                  className="min-h-11 rounded-full border-[1.5px] border-ink px-4 font-display text-sm font-semibold uppercase tracking-wider hover:bg-caution-soft disabled:opacity-40">
                  {c}
                </button>
              ))}
            </div>
          )}
          <form className="flex items-stretch gap-2" onSubmit={(e) => { e.preventDefault(); send(); }}>
            <button
              type="button"
              disabled={busy}
              onClick={rec.recording ? rec.stop : rec.start}
              aria-label={rec.recording ? "Stop recording answer" : "Answer by voice"}
              className={`grid w-14 shrink-0 place-items-center rounded-md border-[1.5px] border-ink transition disabled:opacity-40 ${rec.recording ? "animate-pulse-ring bg-ink text-signal" : "bg-signal"}`}
            >
              {rec.recording ? <StopIcon className="size-6" /> : <MicIcon className="size-6" />}
            </button>
            <input
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder={rec.recording ? "Listening…" : "Type your answer"}
              className="field-input min-w-0 flex-1"
              enterKeyHint="send"
            />
            <button type="submit" disabled={busy || !text.trim()} aria-label="Send answer"
              className="grid w-14 shrink-0 place-items-center rounded-md border-[1.5px] border-ink bg-ink text-paper disabled:opacity-40">
              <SendIcon className="size-6" />
            </button>
          </form>
          {rec.error && <p className="text-sm text-danger">{rec.error}</p>}
        </div>
      )}
    </Card>
  );
}
