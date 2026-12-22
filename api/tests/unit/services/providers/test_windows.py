"""Which context window a model gets (spec P4-15)."""

from uuid import UUID, uuid4

import httpx

from libs.caller import WorkspaceId
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from providers.model.openrouter import OpenRouterModelPlugin
from providers.registry import PluginCatalog, builtin_model_plugins
from services.providers.windows import ASSUMED_CONTEXT_WINDOW, ContextWindowService
from tests.fakes.tools import MockOutbound

WS = WorkspaceId(UUID("00000000-0000-0000-0000-000000000001"))


class InMemoryWindows:
    def __init__(self) -> None:
        self.rows: dict[tuple[WorkspaceId, str, str], int] = {}

    def get(self, workspace_id: WorkspaceId, provider: str, model: str) -> int | None:
        return self.rows.get((workspace_id, provider, model))

    def save(self, workspace_id: WorkspaceId, provider: str, model: str, tokens: int | None) -> None:
        if tokens is None:
            self.rows.pop((workspace_id, provider, model), None)
        else:
            self.rows[workspace_id, provider, model] = tokens


def test_an_entered_window_comes_first_then_the_detected_one_then_a_low_guess() -> None:
    store = InMemoryWindows()
    windows = ContextWindowService(PluginCatalog(builtin_model_plugins(GuardedOutboundHttp(OutboundPolicy()))), store)

    assert windows.window(WS, "openai", "gpt-4o-mini") == 128_000
    assert windows.window(WS, "openai", "gpt-nobody-knows") == ASSUMED_CONTEXT_WINDOW
    assert windows.window(WS, "custom:lan", "gpt-4o-mini") == ASSUMED_CONTEXT_WINDOW

    store.save(WS, "custom:lan", "gpt-4o-mini", 8_192)
    store.save(WS, "openai", "gpt-4o-mini", 16_000)

    assert windows.window(WS, "custom:lan", "gpt-4o-mini") == 8_192
    assert windows.window(WS, "openai", "gpt-4o-mini") == 16_000
    assert windows.window(WorkspaceId(uuid4()), "openai", "gpt-4o-mini") == 128_000


def test_openrouter_windows_come_from_its_model_list_read_once() -> None:
    data = [{"id": "z-ai/glm-5.3:free", "context_length": 1_048_576}, {"id": "odd/model", "context_length": None}]
    outbound = MockOutbound(lambda _: httpx.Response(200, json={"data": data}))
    plugin = OpenRouterModelPlugin(outbound)

    assert plugin.context_window("z-ai/glm-5.3:free") == 1_048_576
    assert plugin.context_window("odd/model") is None
    assert len(outbound.requests) == 1


def test_a_failed_model_list_falls_back_and_is_not_asked_again_at_once() -> None:
    outbound = MockOutbound(lambda _: httpx.Response(503))
    plugin = OpenRouterModelPlugin(outbound)

    assert plugin.context_window("openai/gpt-6-luna") == 1_050_000
    assert plugin.context_window("z-ai/glm-5.3:free") is None
    assert len(outbound.requests) == 1
