"""Health endpoint, used by Docker healthchecks and load balancers."""

from fastapi import APIRouter
from pydantic import BaseModel

from extensions.dependencies import ServicesDep

router = APIRouter(tags=["system"])


class HealthResponse(BaseModel):
    name: str
    version: str
    status: str


@router.get("/health", response_model=HealthResponse)
def get_health(services: ServicesDep) -> HealthResponse:
    report = services.health.check()
    return HealthResponse(name=report.name, version=report.version, status=report.state.value)
