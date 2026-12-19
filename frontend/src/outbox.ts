// Notes captured without a connection (basement, server room). Kept in IndexedDB, which stores Blobs and
// survives closing the tab, and uploaded when the ticket is open and the phone is back online.
// The item is raw (not yet redacted: that happens on the server), so it is deleted as soon as it is uploaded.

export interface Pending {
  id: number;
  ticket_id: string;
  kind: "audio" | "note";
  blob?: Blob;
  filename?: string;
  text?: string;
  at: string;
}

// ponytail: opens the database per call; keep one connection if this ever gets hot.
function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const r = indexedDB.open("techdoc-outbox", 1);
    r.onupgradeneeded = () => r.result.createObjectStore("pending", { keyPath: "id", autoIncrement: true }).createIndex("ticket", "ticket_id");
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
}

async function run<T>(mode: IDBTransactionMode, op: (s: IDBObjectStore) => IDBRequest): Promise<T> {
  const store = (await open()).transaction("pending", mode).objectStore("pending");
  return new Promise((resolve, reject) => {
    const r = op(store);
    r.onsuccess = () => resolve(r.result as T);
    r.onerror = () => reject(r.error);
  });
}

export const outbox = {
  add: (p: Omit<Pending, "id" | "at">) => run<number>("readwrite", (s) => s.add({ ...p, at: new Date().toISOString() })),
  list: (ticket_id: string) => run<Pending[]>("readonly", (s) => s.index("ticket").getAll(ticket_id)),
  remove: (id: number) => run<undefined>("readwrite", (s) => s.delete(id)),
};

/** fetch() rejects with a TypeError only when the request never got an answer (no network, DNS, offline). */
export const isNetworkError = (e: unknown) => e instanceof TypeError || !navigator.onLine;
