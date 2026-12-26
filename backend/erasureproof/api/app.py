"""HTTP API. Thin: every route validates input and calls one service method."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from erasureproof import __version__
from erasureproof.certificate.html import render
from erasureproof.config import Settings
from erasureproof.executor.faults import FaultMode
from erasureproof.service import ErasureService, WorkflowError


class CreateRequest(BaseModel):
    user_id: str = Field(examples=["maya"])
    fact_ids: list[str] = Field(min_length=1, examples=[["maya-cardiology", "maya-hardship"]])
    faults: FaultMode = "none"


class ExecuteRequest(BaseModel):
    only_unfinished: bool = False


class RemediateRequest(BaseModel):
    record_ids: list[str] = Field(min_length=1)


class AskRequest(BaseModel):
    user_id: str
    question: str = Field(min_length=1, max_length=400)


def create_app(settings: Settings | None = None, *, evaluate_on_start: bool = True) -> FastAPI:
    settings = settings or Settings()
    service = ErasureService(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if evaluate_on_start and service.workflow.latest_evaluation() is None:
            service.start_evaluation()
        yield

    app = FastAPI(
        title="ErasureProof API",
        version=__version__,
        description="Lineage-aware deletion and adversarial verification for AI agents. "
        "All data is synthetic.",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.state.service = service

    @app.exception_handler(KeyError)
    async def not_found(_: Request, error: KeyError) -> JSONResponse:
        return JSONResponse({"detail": str(error.args[0])}, status_code=404)

    @app.exception_handler(WorkflowError)
    async def conflict(_: Request, error: WorkflowError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=409)

    @app.middleware("http")
    async def headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # system
    @app.get("/api/health", tags=["system"])
    def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__, "assistant": service.model.name}

    @app.get("/api/connectors", tags=["system"])
    def connectors() -> list[dict[str, Any]]:
        """Connector manifests, with each store's operations described as tools."""
        return [c.manifest() for c in service.connectors]

    @app.post("/api/demo/reset", tags=["system"])
    def reset() -> dict[str, str]:
        """Reload the synthetic data and clear all requests. Evaluations are kept."""
        service.reset()
        return {"status": "reset"}

    @app.get("/api/jobs/{job_id}", tags=["system"])
    def job(job_id: str) -> dict[str, Any]:
        return service.jobs.get(job_id)

    # data
    @app.get("/api/users", tags=["data"])
    def users() -> list[dict[str, Any]]:
        return service.catalog.users()

    @app.get("/api/facts", tags=["data"])
    def facts() -> list[dict[str, Any]]:
        return [f.to_dict() for f in service.catalog.facts()]

    @app.get("/api/lineage/{user_id}/{fact_id}", tags=["data"])
    def lineage(user_id: str, fact_id: str) -> dict[str, Any]:
        return service.lineage(user_id, fact_id)

    @app.post("/api/assistant/ask", tags=["data"])
    def ask(body: AskRequest) -> dict[str, Any]:
        """Ask the fictional Northstar assistant a question, as that person."""
        if body.user_id not in {u["user_id"] for u in service.catalog.users()}:
            raise HTTPException(404, f"Unknown user {body.user_id}")
        return service.ask(body.user_id, body.question)

    # requests
    @app.get("/api/requests", tags=["requests"])
    def requests() -> list[dict[str, Any]]:
        keep = ("request_id", "created_at", "user_id", "fact_ids", "stage", "certificate_id")
        return [{k: r[k] for k in keep} for r in service.workflow.requests()]

    @app.post("/api/requests", tags=["requests"], status_code=201)
    def create(body: CreateRequest) -> dict[str, Any]:
        """Open an erasure request and record what the probes can recover beforehand."""
        return service.create_request(body.user_id, body.fact_ids, body.faults)

    @app.get("/api/requests/{request_id}", tags=["requests"])
    def detail(request_id: str) -> dict[str, Any]:
        return service.detail(request_id)

    @app.get("/api/requests/{request_id}/events", tags=["requests"])
    def events(request_id: str) -> list[dict[str, Any]]:
        return service.workflow.events(request_id)

    @app.post("/api/requests/{request_id}/baseline", tags=["requests"])
    def baseline(request_id: str) -> dict[str, Any]:
        """Delete only the original message and file, then probe."""
        return service.run_baseline(request_id)

    @app.post("/api/requests/{request_id}/plan", tags=["requests"])
    def plan(request_id: str) -> dict[str, Any]:
        return service.plan(request_id)

    @app.post("/api/requests/{request_id}/execute", tags=["requests"], status_code=202)
    def execute(request_id: str, body: ExecuteRequest) -> dict[str, Any]:
        """Run the plan in the background. Safe to call again after it finishes."""
        return service.execute(request_id, body.only_unfinished)

    @app.post("/api/requests/{request_id}/verify", tags=["requests"])
    def verify(request_id: str) -> dict[str, Any]:
        return service.verify(request_id)

    @app.post("/api/requests/{request_id}/remediate", tags=["requests"], status_code=202)
    def remediate(request_id: str, body: RemediateRequest) -> dict[str, Any]:
        """Delete copies the probes exposed, after a person has approved each one."""
        return service.remediate(request_id, body.record_ids)

    @app.post("/api/requests/{request_id}/certificate", tags=["certificates"], status_code=201)
    def certify(request_id: str) -> dict[str, Any]:
        return service.certify(request_id)

    # certificates
    @app.get("/api/certificates/{certificate_id}", tags=["certificates"])
    def certificate(certificate_id: str) -> dict[str, Any]:
        return service.workflow.certificate(certificate_id)

    @app.get("/api/certificates/{certificate_id}/report.html", tags=["certificates"])
    def certificate_html(certificate_id: str) -> HTMLResponse:
        return HTMLResponse(render(service.workflow.certificate(certificate_id)))

    @app.post("/api/certificates/verify", tags=["certificates"])
    def verify_certificate(certificate: dict[str, Any]) -> dict[str, Any]:
        return service.certificates.verify(certificate)

    # evaluation
    @app.post("/api/evaluation/run", tags=["evaluation"], status_code=202)
    def run_evaluation() -> dict[str, Any]:
        return service.jobs.get(service.start_evaluation())

    @app.get("/api/evaluation/latest", tags=["evaluation"])
    def latest_evaluation() -> dict[str, Any]:
        """The latest benchmark, or the job producing it if none has finished yet."""
        row = service.db.one(
            "SELECT job_id FROM jobs WHERE kind='evaluation' ORDER BY rowid DESC LIMIT 1"
        )
        return {
            "evaluation": service.workflow.latest_evaluation(),
            "job": service.jobs.get(row["job_id"]) if row else None,
        }

    _serve_frontend(app, settings.frontend_dist)
    return app


def _serve_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the built dashboard from the same origin, when it has been built."""
    root = dist.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> Response:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "No such endpoint")
        target = (root / path).resolve()
        if target.is_relative_to(root) and target.is_file():
            return FileResponse(target)
        if (root / "index.html").is_file():
            return FileResponse(root / "index.html")
        return JSONResponse(
            {"detail": "The dashboard is not built. Run `npm run build` in frontend/."},
            status_code=404,
        )
