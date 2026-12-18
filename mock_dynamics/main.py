"""Mock Dynamics 365 Web API (OData v4 flavoured) for the TechDoc MVP.

Only the slice the backend needs: read incidents, patch an incident, create and
list appointments. State lives in memory and is re-seeded on start or reset.
"""
import copy
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Response

API = "/api/data/v9.2"
SEED = json.loads((Path(__file__).parent / "seed" / "tickets.json").read_text())
REQUIRED_APPOINTMENT_FIELDS = (
    "subject",
    "scheduledstart",
    "scheduledend",
    "regardingobjectid_incident@odata.bind",
)


def create_app() -> FastAPI:
    app = FastAPI(title="Mock Dynamics 365 Web API", version="9.2-mock")
    state: dict = {}

    def reset() -> None:
        state["incidents"] = {t["ticket_id"]: copy.deepcopy(t) for t in SEED}
        state["appointments"] = {}
        state["fail_next"] = 0

    reset()

    def maybe_fail() -> None:
        # Demo/test hook: make the next N writes fail like a flaky upstream.
        if state["fail_next"] > 0:
            state["fail_next"] -= 1
            raise HTTPException(503, "Service temporarily unavailable (injected by /_mock/fail-next)")

    def incident(ticket_id: str) -> dict:
        if ticket_id not in state["incidents"]:
            raise HTTPException(404, f"incident {ticket_id} not found")
        return state["incidents"][ticket_id]

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get(f"{API}/incidents")
    def list_incidents():
        return {"@odata.context": f"{API}/$metadata#incidents", "value": list(state["incidents"].values())}

    @app.get(API + "/incidents({ticket_id})")
    def get_incident(ticket_id: str):
        return incident(ticket_id)

    @app.patch(API + "/incidents({ticket_id})", status_code=204)
    def patch_incident(ticket_id: str, changes: dict = Body(...)):
        target = incident(ticket_id)
        unknown = [k for k in changes if not k.startswith("td_") and k != "status"]
        if unknown:
            raise HTTPException(400, f"unknown or read-only attributes: {unknown}")
        maybe_fail()
        target.update(changes)
        target["modifiedon"] = datetime.now(timezone.utc).isoformat()
        return Response(status_code=204)

    @app.post(f"{API}/appointments", status_code=201)
    def create_appointment(response: Response, payload: dict = Body(...)):
        missing = [f for f in REQUIRED_APPOINTMENT_FIELDS if not payload.get(f)]
        if missing:
            raise HTTPException(400, f"missing required attributes: {missing}")
        ref = re.fullmatch(r"/incidents\((.+)\)", payload["regardingobjectid_incident@odata.bind"])
        if not ref:
            raise HTTPException(400, "regardingobjectid_incident@odata.bind must look like /incidents(<id>)")
        incident(ref.group(1))
        maybe_fail()
        appointment_id = str(uuid.uuid4())
        record = {
            "activityid": appointment_id,
            "_regardingobjectid_value": ref.group(1),
            "createdon": datetime.now(timezone.utc).isoformat(),
            **payload,
        }
        state["appointments"][appointment_id] = record
        response.headers["OData-EntityId"] = f"{API}/appointments({appointment_id})"
        return record

    @app.get(f"{API}/appointments")
    def list_appointments(ticket_id: str | None = None):
        rows = [a for a in state["appointments"].values() if ticket_id in (None, a["_regardingobjectid_value"])]
        return {"@odata.context": f"{API}/$metadata#appointments", "value": rows}

    @app.post("/_mock/fail-next")
    def fail_next(count: int = 1):
        state["fail_next"] = count
        return {"fail_next": count}

    @app.post("/_mock/reset")
    def reset_endpoint():
        reset()
        return {"status": "reset"}

    return app


app = create_app()
