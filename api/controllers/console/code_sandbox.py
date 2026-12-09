"""The workspace's code sandbox: provider, limits, and connection check (spec P3-05)."""

from fastapi import APIRouter
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from controllers.console.providers import ConnectionCheckResponse, FormFieldResponse, field_response
from extensions.dependencies import ServicesDep
from services.sandbox.contracts import SandboxLimits, SandboxSettings
from services.sandbox.service import SandboxView

router = APIRouter(prefix="/console/api/code-sandbox", tags=["code-sandbox"])


class SandboxLimitsModel(BaseModel):
    timeout_seconds: int = Field(ge=1, description="Wall time of one run.")
    memory_mb: int = Field(ge=1)
    output_chars: int = Field(ge=1, description="Printed text of one run, stdout and stderr together.")


class SandboxProviderResponse(BaseModel):
    name: str
    label: str
    description: str
    configured: bool = Field(description="Credentials are saved, or the provider needs none.")
    credential_schema: list[FormFieldResponse]
    credentials: dict[str, str] = Field(description="Masked. Send a masked value back to keep it.")
    supports_internet: bool
    limits_memory: bool = Field(description="False: the provider fixes the memory itself and ignores `memory_mb`.")


class CodeSandboxResponse(BaseModel):
    provider: str
    limits: SandboxLimitsModel
    ceilings: SandboxLimitsModel = Field(description="The operator's highest allowed limits.")
    internet_access: bool
    providers: list[SandboxProviderResponse]


class SaveCodeSandboxRequest(BaseModel):
    provider: str = Field(max_length=32)
    limits: SandboxLimitsModel
    internet_access: bool = False
    credentials: dict[str, str] | None = Field(default=None, description="Omit to keep the saved ones.")


class CheckCodeSandboxRequest(BaseModel):
    provider: str = Field(max_length=32)
    credentials: dict[str, str] | None = Field(default=None, description="Unsaved values; omit to check saved ones.")


def _limits(limits: SandboxLimits) -> SandboxLimitsModel:
    return SandboxLimitsModel(
        timeout_seconds=limits.timeout_seconds, memory_mb=limits.memory_mb, output_chars=limits.output_chars
    )


def _view(view: SandboxView) -> CodeSandboxResponse:
    return CodeSandboxResponse(
        provider=view.settings.provider,
        limits=_limits(view.settings.limits),
        ceilings=_limits(view.ceilings),
        internet_access=view.settings.internet_access,
        providers=[
            SandboxProviderResponse(
                name=p.manifest.name,
                label=p.manifest.label,
                description=p.manifest.description,
                configured=p.configured,
                credential_schema=[field_response(f) for f in p.manifest.credential_schema],
                credentials=dict(p.credentials),
                supports_internet=p.manifest.supports_internet,
                limits_memory=p.manifest.limits_memory,
            )
            for p in view.providers
        ],
    )


@router.get("", response_model=CodeSandboxResponse)
def get_code_sandbox(caller: AdminDep, services: ServicesDep) -> CodeSandboxResponse:
    return _view(services.code_sandbox.view(caller))


@router.put("", response_model=CodeSandboxResponse)
def save_code_sandbox(body: SaveCodeSandboxRequest, caller: AdminDep, services: ServicesDep) -> CodeSandboxResponse:
    settings = SandboxSettings(body.provider, SandboxLimits(**body.limits.model_dump()), body.internet_access)
    return _view(services.code_sandbox.save(caller, settings, body.credentials))


@router.post("/check", response_model=ConnectionCheckResponse)
def check_code_sandbox(
    body: CheckCodeSandboxRequest, caller: AdminDep, services: ServicesDep
) -> ConnectionCheckResponse:
    """Runs `print(1 + 1)` in the sandbox."""
    result = services.code_sandbox.check(caller, body.provider, body.credentials)
    kind = result.error_kind.value if result.error_kind else None
    return ConnectionCheckResponse(ok=result.ok, error_kind=kind, message=result.message)
