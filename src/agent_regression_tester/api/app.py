"""HTTP API and static hosting of the built web interface, on one origin.

Access model (single operator):
  ART_OPERATOR_TOKEN set  -> reads are open, starting and cancelling runs need the token
                             sent as "Authorization: Bearer <token>". A bearer header is
                             never attached automatically by a browser, so a third-party
                             page cannot forge these requests.
  no token, loopback host -> open (local development)
  no token, other host    -> read-only
"""

from __future__ import annotations

import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .. import comparison, registry, service
from ..runner import Busy, Runner
from ..storage import Storage

LOOPBACK = {"127.0.0.1", "localhost", "::1"}
MAX_BODY = 10_000


class StartRun(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent: str = Field(max_length=100)
    dataset: str = Field(max_length=100)
    trials: int = Field(default=1, ge=1, le=10)


def create_app(
    storage: Storage | None = None, host: str = "127.0.0.1", web_dir: Path | None = None
) -> FastAPI:
    token = os.environ.get("ART_OPERATOR_TOKEN") or None
    if token and len(token) < 16:
        raise RuntimeError("ART_OPERATOR_TOKEN must be at least 16 characters.")
    access = "token" if token else "open" if host in LOOPBACK else "read_only"
    store = storage or Storage(service.database_path())

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        store.mark_interrupted()
        seed = os.environ.get("ART_SEED_DIR")
        if seed:
            import json

            for path in sorted(Path(seed).glob("run*.json")):
                service.import_run(store, json.loads(path.read_text()))
        yield

    app = FastAPI(
        title="Agent Regression Tester",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.state.storage = store
    runner = app.state.runner = Runner(store)

    def operator(authorization: str | None = Header(default=None)) -> None:
        if access == "read_only":
            raise HTTPException(403, "This instance is read-only.")
        if token and not secrets.compare_digest(authorization or "", f"Bearer {token}"):
            raise HTTPException(401, "An operator token is required.")

    @app.middleware("http")
    async def harden(request: Request, call_next):
        if request.method in ("POST", "PUT", "PATCH"):
            length = request.headers.get("content-length")
            if length is None or not length.isdigit() or int(length) > MAX_BODY:
                return JSONResponse(
                    {"detail": "Request body missing a length or too large."}, status_code=413
                )
        if access == "open":
            # Without a token, refuse other Host names (DNS rebinding) and foreign origins.
            name = (request.url.hostname or "").lower()
            origin = request.headers.get("origin")
            if name not in LOOPBACK | {"testserver"} or (
                request.method == "POST"
                and origin
                and origin.split("://")[-1] != request.headers.get("host")
            ):
                return JSONResponse({"detail": "Cross-origin request refused."}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not request.url.path.startswith("/api/docs"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                "frame-ancestors 'none'"
            )
        return response

    @app.exception_handler(LookupError)
    async def missing(_: Request, error: LookupError):
        return JSONResponse({"detail": str(error)}, status_code=404)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, __: Exception):
        return JSONResponse({"detail": "Internal error."}, status_code=500)

    def run_view(run_id: str) -> dict:
        run = service.need_run(store, run_id)
        return {
            **run.model_dump(),
            "summary": comparison.summarize(store.trials(run_id)).model_dump(),
        }

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/api/v1/agents")
    def agents() -> dict:
        return {
            "access": access,
            "live_configured": registry.live_configured(),
            "agents": [
                {
                    "id": key,
                    "version": a.info.version,
                    "kind": a.info.kind,
                    "model_id": a.info.model_id,
                    "description": a.info.description,
                }
                for key, a in registry.agents().items()
            ],
        }

    @app.get("/api/v1/datasets")
    def datasets() -> list[dict]:
        return [
            {"id": d.id, "version": d.version, "split": d.split, "cases": len(d.cases)}
            for d in service.datasets().values()
        ]

    @app.post("/api/v1/runs", status_code=202, dependencies=[Depends(operator)])
    def start(body: StartRun) -> dict:
        found_agents, found_sets = registry.agents(), service.datasets()
        if body.agent not in found_agents or body.dataset not in found_sets:
            raise HTTPException(404, "Unknown agent or dataset.")
        try:
            run = runner.start(found_agents[body.agent], found_sets[body.dataset], body.trials)
        except Busy as error:
            raise HTTPException(409, str(error)) from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        return run_view(run.run_id)

    @app.get("/api/v1/runs")
    def runs() -> list[dict]:
        return [run_view(r.run_id) for r in store.list_runs()]

    @app.get("/api/v1/runs/{run_id}")
    def run_detail(run_id: str) -> dict:
        view = run_view(run_id)
        view["trials"] = [
            {
                "trial_id": t.trial_id,
                "case_id": t.case_id,
                "trial_index": t.trial_index,
                "status": t.status,
                "duration_ms": t.result.duration_ms,
                "tool_calls": len(t.result.tool_calls or []),
                "reasons": [c.reason for c in t.checks if c.status != "passed"]
                or ([t.result.error] if t.result.error else []),
            }
            for t in store.trials(run_id)
        ]
        return view

    @app.post("/api/v1/runs/{run_id}/cancel", dependencies=[Depends(operator)])
    def cancel(run_id: str, request: Request) -> dict:
        service.need_run(store, run_id)
        if not runner.cancel(run_id):
            raise HTTPException(409, "That run is not active.")
        return {"cancelling": run_id}

    @app.get("/api/v1/runs/{run_id}/trials/{trial_id}")
    def trial(run_id: str, trial_id: str) -> dict:
        run = service.need_run(store, run_id)
        found = store.get_trial(run_id, trial_id)
        if found is None:
            raise LookupError("no such trial")
        dataset = service.datasets().get(run.manifest.dataset_id.split("@")[0])
        case = next((c for c in dataset.cases if c.id == found.case_id), None) if dataset else None
        return {"trial": found.model_dump(), "case": case.model_dump() if case else None}

    @app.get("/api/v1/compare")
    def compare(baseline: str, candidate: str) -> dict:
        return service.compare_runs(store, baseline, candidate).model_dump()

    @app.get("/api/v1/runs/{run_id}/export")
    def export(run_id: str) -> JSONResponse:
        return JSONResponse(
            service.export_run(store, run_id),
            headers={
                "Content-Disposition": f'attachment; filename="run-{run_id}.json"'
                if run_id.replace("_", "").isalnum()
                else "attachment"
            },
        )

    dist = web_dir or Path(os.environ.get("ART_WEB_DIR") or "web/dist")
    if (dist / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                raise HTTPException(404, "Not found.")
            return FileResponse(dist / "index.html")

    return app
