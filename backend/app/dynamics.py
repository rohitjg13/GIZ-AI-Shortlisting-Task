"""Thin client for the (mock) Dynamics 365 Web API."""
import os

import httpx

from backend.app.models import Ticket

API = "/api/data/v9.2"


class DynamicsError(Exception):
    pass


class DynamicsClient:
    def __init__(self, base_url: str | None = None, http: httpx.Client | None = None):
        base_url = base_url or os.getenv("DYNAMICS_BASE_URL", "http://localhost:8001")
        self.http = http or httpx.Client(base_url=base_url, timeout=10)

    def _call(self, method: str, path: str, json: dict | None = None) -> httpx.Response:
        try:
            r = self.http.request(method, path, json=json)
        except httpx.HTTPError as e:
            raise DynamicsError(f"{method} {path}: {type(e).__name__}") from e
        if r.status_code >= 400:
            raise DynamicsError(f"{method} {path} -> HTTP {r.status_code}")
        return r

    def list_tickets(self) -> list[Ticket]:
        return [Ticket(**t) for t in self._call("GET", f"{API}/incidents").json()["value"]]

    def get_ticket(self, ticket_id: str) -> Ticket:
        return Ticket(**self._call("GET", f"{API}/incidents({ticket_id})").json())

    def create_appointment(self, payload: dict) -> str:
        return self._call("POST", f"{API}/appointments", payload).json()["activityid"]

    def update_incident(self, ticket_id: str, payload: dict) -> None:
        self._call("PATCH", f"{API}/incidents({ticket_id})", payload)
