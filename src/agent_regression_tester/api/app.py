"""HTTP API and static hosting of the built web interface, on one origin.

Access model (single operator):
  ART_OPERATOR_TOKEN set  -> reads are open, starting and cancelling runs need the token
                             sent as "Authorization: Bearer <token>". A bearer header is
                             never attached automatically by a browser, so a third-party
                             page cannot forge these requests.
  ART_PUBLIC_SCRIPTED=1   -> public: anonymous visitors may start allowlisted rule-based
                             evaluations only. They are rate limited, stored in a throwaway
                             database and never reach a language model (see public.py).
                             Ignored when an operator token is set.
  no token, loopback host -> open (local development)
  no token, other host    -> read-only
"""

from __future__ import annotations

import ipaddress
import logging
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .. import comparison, public, registry, service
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
    visitors = not token and os.environ.get("ART_PUBLIC_SCRIPTED") == "1"
    access = (
        "token" if token else "public" if visitors else "open" if host in LOOPBACK else "read_only"
    )
    # Set only behind a proxy that overwrites this header with the real client address.
    ip_header = os.environ.get("ART_CLIENT_IP_HEADER")
    if visitors and not ip_header:
        logging.getLogger("uvicorn.error").warning(
            "Public mode without ART_CLIENT_IP_HEADER: behind a proxy all visitors share one limit."
        )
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
    sandbox = app.state.sandbox = public.Sandbox() if visitors else None
    # Comparisons and exports are the expensive reads.
    reads = app.state.reads = public.RateLimiter(per_client=60, overall=300, window=60)

    # Every API read is limited too, so no endpoint is a free way to burn the CPU.
    every_read = app.state.every_read = public.RateLimiter(per_client=240, overall=1500, window=60)

    def client_of(request: Request) -> str:
        """The configured header must hold exactly one address; anything else is ignored."""
        if ip_header:
            try:
                return str(ipaddress.ip_address(request.headers.get(ip_header, "").strip()))
            except ValueError:
                pass
        return request.client.host if request.client else "unknown"

    def throttle(request: Request) -> None:
        if sandbox:
            reads.check(client_of(request))

    def store_of(run_id: str) -> Storage:
        if sandbox and store.get_run(run_id) is None and sandbox.storage.get_run(run_id):
            return sandbox.storage
        return store

    def too_many(error: public.Limited) -> JSONResponse:
        return JSONResponse(
            {"detail": str(error)},
            status_code=429,
            headers={"Retry-After": str(error.retry_after)},
        )

    @app.exception_handler(public.Limited)
    async def limited(_: Request, error: public.Limited):
        return too_many(error)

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
        if access == "public" and request.method == "POST":
            origin = request.headers.get("origin")
            if origin and origin.split("://")[-1] != request.headers.get("host"):
                return JSONResponse({"detail": "Cross-origin request refused."}, status_code=403)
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
        if sandbox and request.method == "GET" and request.url.path.startswith("/api/"):
            try:
                every_read.check(client_of(request))
            except public.Limited as error:
                return too_many(error)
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

    # Finished runs never change, so their summaries and comparisons are computed once.
    cache: dict[tuple[str, ...], dict] = {}

    def cached(key: tuple[str, ...], final: bool, compute) -> dict:
        hit = cache.get(key)  # one lookup: another thread may clear the cache
        if hit is not None:
            return hit
        value = compute()
        if final:
            if len(cache) >= 500:
                cache.clear()
            cache[key] = value
        return value

    def run_view(run_id: str) -> dict:
        found = store_of(run_id)
        run = service.need_run(found, run_id)
        return {
            **run.model_dump(),
            "temporary": found is not store,
            "summary": cached(
                ("summary", run_id),
                run.state == "completed",
                lambda: comparison.summarize(found.trials(run_id)).model_dump(),
            ),
        }

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/api/v1/agents")
    def agents() -> dict:
        offered = sandbox.agents() if sandbox else registry.agents()
        return {
            "access": access,
            "live_configured": not sandbox and registry.live_configured(),
            "max_trials": public.MAX_TRIALS if sandbox else 10,
            "agents": [
                {
                    "id": key,
                    "version": a.info.version,
                    "kind": a.info.kind,
                    "model_id": a.info.model_id,
                    "description": a.info.description,
                }
                for key, a in offered.items()
            ],
        }

    @app.get("/api/v1/datasets")
    def datasets() -> list[dict]:
        return [
            {"id": d.id, "version": d.version, "split": d.split, "cases": len(d.cases)}
            for d in service.datasets().values()
            if not sandbox or d.id in public.DATASETS
        ]

    @app.post("/api/v1/runs", status_code=202, dependencies=[Depends(operator)])
    def start(body: StartRun, request: Request) -> dict:
        if sandbox:
            try:
                run = sandbox.start(
                    client_of(request), body.agent, body.dataset, body.trials, service.datasets()
                )
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            return run_view(run.run_id)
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
        listed = store.list_runs()
        if sandbox:
            sandbox.cleanup()
            listed = sandbox.storage.list_runs() + listed
        views = []
        for run in listed:
            try:
                views.append(run_view(run.run_id))
            except LookupError:  # a visitor run expired while we were listing
                continue
        return views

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
            for t in store_of(run_id).trials(run_id)
        ]
        return view

    @app.post("/api/v1/runs/{run_id}/cancel", dependencies=[Depends(operator)])
    def cancel(run_id: str, request: Request) -> dict:
        if sandbox:
            raise HTTPException(403, "Public runs cannot be cancelled.")
        service.need_run(store, run_id)
        if not runner.cancel(run_id):
            raise HTTPException(409, "That run is not active.")
        return {"cancelling": run_id}

    @app.get("/api/v1/runs/{run_id}/trials/{trial_id}")
    def trial(run_id: str, trial_id: str) -> dict:
        source = store_of(run_id)
        run = service.need_run(source, run_id)
        found = source.get_trial(run_id, trial_id)
        if found is None:
            raise LookupError("no such trial")
        dataset = service.datasets().get(run.manifest.dataset_id.split("@")[0])
        case = next((c for c in dataset.cases if c.id == found.case_id), None) if dataset else None
        return {"trial": found.model_dump(), "case": case.model_dump() if case else None}

    @app.get("/api/v1/compare", dependencies=[Depends(throttle)])
    def compare(baseline: str, candidate: str) -> dict:
        first, second = store_of(baseline), store_of(candidate)
        a, b = service.need_run(first, baseline), service.need_run(second, candidate)
        return cached(
            ("compare", baseline, candidate),
            a.state == b.state == "completed",
            lambda: service.compare_runs(first, baseline, candidate, second).model_dump(),
        )

    @app.get("/api/v1/runs/{run_id}/export", dependencies=[Depends(throttle)])
    def export(run_id: str) -> JSONResponse:
        return JSONResponse(
            service.export_run(store_of(run_id), run_id),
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
