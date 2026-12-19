import { useState } from "react";
import type { Ticket } from "../api";
import { Priority, formatWindow } from "./ui";

const STATUS_LABEL: Record<string, string> = {
  open: "Open",
  resolved: "Resolved",
  waiting_for_parts: "Waiting for parts",
  revisit_scheduled: "Revisit",
};

// "Not resolved" also keeps waiting_for_parts and revisit_scheduled: the technician still has to come back.
const FILTERS = {
  todo: { label: "Not resolved", keep: (t: Ticket) => t.status !== "resolved" },
  resolved: { label: "Resolved", keep: (t: Ticket) => t.status === "resolved" },
  all: { label: "All", keep: () => true },
};
type Filter = keyof typeof FILTERS;

const RANK: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3 };
const byTime = (a: Ticket, b: Ticket) => Date.parse(a.scheduled_start) - Date.parse(b.scheduled_start);
const SORTS = {
  time: byTime,
  priority: (a: Ticket, b: Ticket) => (RANK[a.priority] ?? 9) - (RANK[b.priority] ?? 9) || byTime(a, b),
};
type Sort = keyof typeof SORTS;

// Outside the component so the choice survives opening a ticket and coming back to the list.
const last: { filter: Filter; sort: Sort } = { filter: "todo", sort: "time" };

export function TicketList({ tickets, onOpen }: { tickets: Ticket[]; onOpen: (t: Ticket) => void }) {
  const [filter, setFilter] = useState(last.filter);
  const [sort, setSort] = useState(last.sort);
  const shown = tickets.filter(FILTERS[filter].keep).sort(SORTS[sort]);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-end justify-between gap-3">
        <h1 className="font-display text-3xl font-bold uppercase leading-none tracking-tight">Today's jobs</h1>
        <label className="flex items-center gap-2 font-mono text-xs text-muted">
          sort
          <select
            value={sort}
            onChange={(e) => setSort((last.sort = e.target.value as Sort))}
            className="min-h-11 rounded-md border-[1.5px] border-ink bg-card px-2 font-display text-sm font-semibold uppercase tracking-wider text-ink"
          >
            <option value="time">Time</option>
            <option value="priority">Priority</option>
          </select>
        </label>
      </div>

      <div role="group" aria-label="Filter tickets by status" className="flex flex-wrap gap-2">
        {(Object.keys(FILTERS) as Filter[]).map((f) => (
          <button
            key={f}
            aria-pressed={filter === f}
            onClick={() => setFilter((last.filter = f))}
            className={`min-h-11 rounded-full border-[1.5px] border-ink px-4 font-display text-sm font-semibold uppercase tracking-wider ${
              filter === f ? "bg-ink text-paper" : "hover:bg-caution-soft"
            }`}
          >
            {FILTERS[f].label} <span className="ml-1 font-mono text-xs opacity-70">{tickets.filter(FILTERS[f].keep).length}</span>
          </button>
        ))}
      </div>

      {shown.length === 0 && tickets.length > 0 && (
        <p className="py-10 text-center text-muted">{filter === "todo" ? "Every job is resolved." : "No tickets here yet."}</p>
      )}
      <ul className="grid gap-4 md:grid-cols-2">
        {shown.map((t, i) => (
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
