import type { Ticket } from "../api";
import { Priority, formatWindow } from "./ui";

const STATUS_LABEL: Record<string, string> = {
  open: "Open",
  resolved: "Resolved",
  waiting_for_parts: "Waiting for parts",
  revisit_scheduled: "Revisit",
};

export function TicketList({ tickets, onOpen }: { tickets: Ticket[]; onOpen: (t: Ticket) => void }) {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-end justify-between">
        <h1 className="font-display text-3xl font-bold uppercase leading-none tracking-tight">Today's jobs</h1>
        <span className="font-mono text-xs text-muted">{tickets.length} tickets</span>
      </div>
      <ul className="grid gap-4 md:grid-cols-2">
        {tickets.map((t, i) => (
          <li key={t.ticket_id} className="animate-rise" style={{ animationDelay: `${i * 45}ms` }}>
            <button
              onClick={() => onOpen(t)}
              className="tag group block w-full text-left transition hover:-translate-y-0.5 hover:shadow-[0_4px_0_var(--color-ink)] active:translate-y-0 active:shadow-none"
            >
              <div className="flex items-center justify-between gap-2 px-4 pt-3">
                <span className="font-mono text-sm font-semibold">{t.ticket_id}</span>
                <div className="flex items-center gap-2">
                  {t.status !== "open" && (
                    <span className="rounded-sm border border-ok px-1.5 py-0.5 font-display text-xs font-bold uppercase tracking-widest text-ok">
                      {STATUS_LABEL[t.status] ?? t.status}
                    </span>
                  )}
                  <Priority level={t.priority} />
                </div>
              </div>
              <div className="px-4 pb-3 pt-1">
                <p className="font-display text-xl font-semibold leading-tight">{t.title}</p>
                <p className="mt-0.5 text-[15px] text-ink-soft">{t.customer}</p>
              </div>
              <div className="tag-perf grid grid-cols-2 gap-x-3 px-4 py-2.5 text-sm">
                <span className="truncate font-mono text-[13px]">{t.device.model}</span>
                <span className="text-right font-mono text-[13px] text-muted">{formatWindow(t.scheduled_start, t.scheduled_end)}</span>
              </div>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
