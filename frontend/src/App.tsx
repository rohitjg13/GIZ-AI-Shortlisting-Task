import { useEffect, useState } from "react";
import { api, type Ticket } from "./api";
import { SessionView } from "./components/SessionView";
import { TicketList } from "./components/TicketList";

// Hash routing (#/TKT-1001) so the phone's back button works without a router library.
const ticketFromHash = () => decodeURIComponent(location.hash.replace(/^#\/?/, "")) || null;

export function App() {
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [backend, setBackend] = useState("");
  const [openId, setOpenId] = useState(ticketFromHash);

  useEffect(() => {
    const onHash = () => setOpenId(ticketFromHash());
    window.addEventListener("hashchange", onHash);
    api.health().then((h) => setBackend(h.model_backend), () => {});
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    if (!openId) api.tickets().then(setTickets, (e) => setError(e.message)); // refresh after each job
  }, [openId]);

  const open = tickets.find((t) => t.ticket_id === openId);

  return (
    <div className="min-h-dvh">
      <header className="sticky top-0 z-20 border-b-[1.5px] border-ink bg-ink text-paper">
        <div className="mx-auto flex max-w-3xl items-center justify-between px-4 py-3">
          <a href="#" className="flex items-center gap-2">
            <span className="size-3.5 rounded-full bg-signal" />
            <span className="font-display text-xl font-bold uppercase tracking-wider">TechDoc</span>
          </a>
          {backend && (
            <span className="rounded-sm border border-paper/30 px-2 py-0.5 font-mono text-[11px] uppercase tracking-wider text-paper/80">
              model: {backend}
            </span>
          )}
        </div>
      </header>
      <main className="mx-auto max-w-3xl px-4 py-5">
        {error && <p role="alert" className="mb-4 rounded-md border-[1.5px] border-danger bg-danger-soft p-3 text-danger">Backend unreachable: {error}</p>}
        {openId && open ? (
          <SessionView key={open.ticket_id} ticket={open} onBack={() => (location.hash = "")} />
        ) : openId && !tickets.length ? (
          <OpenById id={openId} onLoaded={setTickets} />
        ) : (
          <TicketList tickets={tickets} onOpen={(t) => (location.hash = `/${t.ticket_id}`)} />
        )}
      </main>
    </div>
  );
}

// Deep link straight to a ticket: load the list first.
function OpenById({ id, onLoaded }: { id: string; onLoaded: (t: Ticket[]) => void }) {
  useEffect(() => {
    api.tickets().then(onLoaded);
  }, [id, onLoaded]);
  return <p className="py-10 text-center text-muted">Loading {id}…</p>;
}
