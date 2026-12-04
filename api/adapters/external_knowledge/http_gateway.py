"""`ExternalGateway` over the SSRF-safe outbound client.

- Redirects are not followed: the bearer key must reach only the configured endpoint.
- Answers are validated record by record; anything outside the contract is an `ExternalCallError`
  whose message never contains the key.
- The probe treats only an unreachable endpoint, 404, 401, and 403 as failures (sources: an
  established platform's endpoint check); a service may well reject an empty query with 400.
"""

import logging
from collections.abc import Mapping
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from enums.knowledge import IdentityMode
from libs.outbound_http import OutboundHttp, OutboundRefusedError
from services.external_knowledge.contracts import (
    Asker,
    ExternalCallError,
    ExternalConnection,
    ExternalQuery,
    ExternalRecord,
)

logger = logging.getLogger(__name__)

PROBE_FAILURES = {
    401: "The service refused the API key.",
    403: "The service refused the API key.",
    404: "The endpoint has no /retrieval path.",
}


class _Record(BaseModel):
    model_config = ConfigDict(extra="ignore")

    content: str
    score: float | None = None
    title: str | None = None


class _Answer(BaseModel):
    model_config = ConfigDict(extra="ignore")

    records: list[_Record] = Field(max_length=1000)


class HttpExternalGateway:
    def __init__(self, outbound: OutboundHttp) -> None:
        self._outbound = outbound

    def check(self, connection: ExternalConnection) -> None:
        body = {"knowledge_id": "", "query": "", "retrieval_setting": {"top_k": 1, "score_threshold": 0.0}}
        response = self._post(connection, body)
        message = PROBE_FAILURES.get(response.status_code)
        if message:
            raise ExternalCallError(message)

    def retrieve(self, connection: ExternalConnection, query: ExternalQuery, asker: Asker) -> list[ExternalRecord]:
        body: dict[str, Any] = {
            "knowledge_id": query.knowledge_id,
            "query": query.query,
            "retrieval_setting": {"top_k": query.top_k, "score_threshold": query.score_threshold},
            "metadata_condition": None,
        }
        user = identity(connection.identity_mode, asker)
        if user is not None:
            body["user"] = user
        response = self._post(connection, body)
        if response.status_code != 200:
            raise ExternalCallError(f"The external service answered {response.status_code}.")
        try:
            answer = _Answer.model_validate_json(response.content)
        except ValidationError as error:
            raise ExternalCallError("The external service answered outside the contract.") from error
        return [
            ExternalRecord(content=r.content, score=min(max(r.score or 0.0, 0.0), 1.0), title=r.title)
            for r in answer.records[: query.top_k]
        ]

    def _post(self, connection: ExternalConnection, body: Mapping[str, Any]) -> httpx.Response:
        headers = {"Authorization": f"Bearer {connection.api_key}", "Content-Type": "application/json"}
        try:
            with self._outbound.client() as client:
                return client.post(
                    f"{connection.endpoint}/retrieval",
                    json=body,
                    headers=headers,
                    timeout=connection.timeout_seconds,
                    follow_redirects=False,
                )
        except OutboundRefusedError as error:
            raise ExternalCallError("The endpoint is on a blocked address.") from error
        except httpx.TimeoutException as error:
            raise ExternalCallError("The external service did not answer in time.") from error
        except httpx.HTTPError as error:
            logger.info("External knowledge call failed: %s", type(error).__name__)
            raise ExternalCallError("The external service could not be reached.") from error


def identity(mode: IdentityMode, asker: Asker) -> dict[str, Any] | None:
    """The `user` field for the identity mode; None means the field is left out."""
    if mode is IdentityMode.NONE:
        return None
    user: dict[str, Any] = {"id": asker.subject, "anonymous": asker.subject is None, "roles": list(asker.role_names)}
    if mode is IdentityMode.FULL:
        user["attributes"] = dict(asker.attributes)
    return user
