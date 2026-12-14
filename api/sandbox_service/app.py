"""HTTP interface of the sandbox process: `POST /run` and `GET /health`."""

import hmac
import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from pydantic_monty import Monty

from sandbox_service.key import service_key
from sandbox_service.runner import Finished, Limits, run

MAX_TIMEOUT_SECONDS = 120
MAX_MEMORY_MB = 2048
WAIT_FOR_WORKER_SECONDS = 5.0


class RunRequest(BaseModel):
    """Bounds of last resort; the harness applies the admin's limits."""

    code: str = Field(max_length=200_000)
    timeout_seconds: float = Field(gt=0, le=MAX_TIMEOUT_SECONDS)
    memory_mb: int = Field(gt=0, le=MAX_MEMORY_MB)
    output_chars: int = Field(gt=0, le=1_000_000)


def create_app() -> FastAPI:
    key = service_key()
    processes = int(os.environ.get("SANDBOX_PROCESSES") or 2)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        with Monty(
            min_processes=1,
            max_processes=processes,
            checkout_timeout=WAIT_FOR_WORKER_SECONDS,
            request_timeout=MAX_TIMEOUT_SECONDS + 10,
            max_checkouts_per_worker=1,
        ) as pool:
            app.state.pool = pool
            yield

    def admit(authorization: Annotated[str, Header()] = "") -> None:
        if not hmac.compare_digest(authorization.encode(), f"Bearer {key}".encode()):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED)

    app = FastAPI(title="Agent Harness sandbox", lifespan=lifespan, openapi_url=None)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/run", dependencies=[Depends(admit)])
    def run_code(body: RunRequest, request: Request) -> Finished:
        limits = Limits(body.timeout_seconds, body.memory_mb, body.output_chars)
        try:
            return run(request.app.state.pool, body.code, limits)
        except TimeoutError as error:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "every interpreter is busy") from error

    return app
