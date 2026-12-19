import { useEffect, useState } from "react";
import { api, type Sample } from "../api";
import { useRecorder } from "../useRecorder";
import { Button, Card, MicIcon, PlayIcon, StopIcon } from "./ui";

interface Props {
  ticketId: string;
  busy: boolean;
  onAudio: (blob: Blob, filename: string) => void;
  onNote: (text: string) => void;
}

type Source = "voice" | "sample" | "note";

const clock = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

export function Capture({ ticketId, busy, onAudio, onNote }: Props) {
  const rec = useRecorder(onAudio);
  const [samples, setSamples] = useState<Sample[]>([]);
  const [picked, setPicked] = useState("");
  const [text, setText] = useState("");
  const [from, setFrom] = useState<Source | null>(null);
  // Shown under whichever control started the request, so the technician sees it while the models run.
  const working = (source: Source) =>
    busy && from === source && (
      <p role="status" className={`${source === "note" ? "mt-3 " : ""}animate-pulse text-center font-display text-sm font-semibold uppercase tracking-widest text-signal-deep`}>
        {source === "note" ? "Extracting the report…" : "Transcribing and extracting…"}
        <span className="block font-sans text-xs normal-case tracking-normal text-muted">On-device models can take up to a minute.</span>
      </p>
    );

  useEffect(() => {
    api.samples().then((all) => {
      const sorted = [...all].sort((a, b) => Number(b.ticket_id === ticketId) - Number(a.ticket_id === ticketId));
      setSamples(sorted);
      setPicked(sorted[0]?.ticket_id === ticketId ? sorted[0].file : "");
    });
  }, [ticketId]);

  async function sendSample() {
    const blob = await (await fetch(api.sampleUrl(picked))).blob();
    onAudio(blob, picked);
  }

  return (
    <div className="flex flex-col gap-4">
      <Card title="Voice note">
        <div className="flex flex-col items-center gap-3 py-3">
          <button
            onClick={rec.recording ? rec.stop : () => { setFrom("voice"); rec.start(); }}
            disabled={busy}
            aria-label={rec.recording ? "Stop recording" : "Start recording"}
            className={`grid size-28 place-items-center rounded-full border-[1.5px] border-ink text-ink transition active:scale-95 disabled:opacity-40 ${
              rec.recording ? "animate-pulse-ring bg-ink text-signal" : "bg-signal shadow-[0_4px_0_var(--color-ink)]"
            }`}
          >
            {rec.recording ? <StopIcon className="size-10" /> : <MicIcon className="size-11" />}
          </button>
          <p className="font-display text-base font-semibold uppercase tracking-widest">
            {rec.recording ? <span className="text-signal-deep">Recording · {clock(rec.seconds)} · tap to stop</span> : "Tap to record"}
          </p>
          <p className="max-w-xs text-center text-sm text-muted">
            Say what you found, what you did, parts, start and end time, and the status.
          </p>
          {rec.error && <p className="text-center text-sm font-medium text-danger">{rec.error}</p>}
          {working("voice")}
        </div>
      </Card>

      <Card title="Sample recordings" aside={<span className="font-mono text-[11px] text-muted">synthetic TTS</span>}>
        <div role="radiogroup" className="flex flex-col gap-2">
          {samples.map((s) => (
            <label
              key={s.file}
              className={`flex min-h-14 cursor-pointer items-center gap-3 rounded-md border-[1.5px] px-3 py-2 transition ${
                picked === s.file ? "border-ink bg-caution-soft" : "border-line hover:border-ink-soft"
              }`}
            >
              <input type="radio" name="sample" className="size-5 accent-[var(--color-signal)]" checked={picked === s.file} onChange={() => setPicked(s.file)} />
              <span className="flex-1 leading-tight">
                <span className="block text-[15px] font-medium">{s.title}</span>
                <span className="font-mono text-xs text-muted">{s.ticket_id}{s.ticket_id === ticketId && " · this ticket"}</span>
              </span>
            </label>
          ))}
        </div>
        {picked && (
          <div className="mt-3 flex flex-col gap-3">
            <audio key={picked} controls src={api.sampleUrl(picked)} className="w-full" />
            <Button variant="dark" disabled={busy} onClick={() => { setFrom("sample"); sendSample(); }}>
              <PlayIcon className="size-4" /> Transcribe sample
            </Button>
            {working("sample")}
          </div>
        )}
      </Card>

      <Card title="Or type the note">
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={4}
          placeholder="Started at 9:10. Replaced the pickup roller… Finished at 10:05. Resolved."
          className="field-input resize-y leading-snug"
        />
        <Button variant="ghost" className="mt-3 w-full" disabled={busy || !text.trim()} onClick={() => { setFrom("note"); onNote(text); }}>
          Submit note
        </Button>
        {working("note")}
      </Card>
    </div>
  );
}
