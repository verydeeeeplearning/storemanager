"""Agent Server에는 업무 DB와 서명 키 대신 서울 내부 인가 API만 연결합니다."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx
from src.domain.errors import PermissionDenied

from agents.shared.factory import AgentScope
from agents.shared.seoul_memory import validate_seoul_client
from agents.shared.storage import StorageBinding, StoragePrincipal, StorageServices


class HttpExecutionAuthority:
    def __init__(self, client: httpx.Client):
        validate_seoul_client(client)
        self.client = client

    def _request(self, body: dict[str, Any]) -> dict[str, Any]:
        try:
            response = self.client.post(
                "/v1/manager/agent-executions/internal/authority", json=body, follow_redirects=False
            )
            if response.status_code != 200:
                raise PermissionDenied("execution authority unavailable")
            return response.json()
        except (httpx.HTTPError, ValueError, KeyError):
            raise PermissionDenied("execution authority unavailable") from None

    @staticmethod
    def _header(headers: Any, name: str) -> str:
        value = headers.get(name) or headers.get(name.encode()) or ""
        return value.decode() if isinstance(value, bytes) else value

    def authenticate(self, headers: Any) -> StoragePrincipal:
        ref = self._header(headers, "x-storeos-storage-ref")
        ticket = self._header(headers, "x-storeos-execution-grant")
        bearer = self._header(headers, "authorization").removeprefix("Bearer ")
        value = self._request(
            {
                "mode": "authenticate",
                "run_id": ref,
                "ticket": ticket or None,
                "bearer": bearer or None,
            }
        )
        source = value["record"]
        return StoragePrincipal(
            AgentScope(source["tenant_id"], source["store_id"], source["actor_id"]),
            ref,
            replay_grant=value.get("replay_grant"),
            operation_ref=value["operation_ref"],
        )

    def current(self, principal: StoragePrincipal) -> dict[str, Any]:
        return self._request(
            {
                "mode": "current",
                "run_id": principal.binding_ref,
                "tenant_id": principal.scope.tenant_id,
                "actor_id": principal.scope.actor_id,
                "operation_ref": principal.operation_ref,
            }
        )

    def resolve(self, ref: str, scope: AgentScope) -> StorageBinding:
        data = self.current(StoragePrincipal(scope, ref))
        from src.infrastructure.agent_execution.authority import FrozenExecution

        return StorageBinding(
            ref,
            scope,
            FrozenExecution.parse(data).thread_id,
            data["source_ref"],
            datetime.fromisoformat(data["input_expires_at"]),
        )

    def check(self, principal: StoragePrincipal) -> None:
        self.current(principal)

    def authorize(self, principal: StoragePrincipal, event: str, value: Any) -> None:
        source = self.current(principal)
        from src.infrastructure.agent_execution.authority import FrozenExecution

        expected_thread = FrozenExecution.parse(source).thread_id
        if value.get("thread_id") is not None and str(value["thread_id"]) != expected_thread:
            raise PermissionDenied("execution targets another thread")
        ref = principal.operation_ref
        if event == "read":
            return
        if ref is None:
            raise PermissionDenied("read identity cannot mutate Agent Server state")
        if event == "update" and (
            principal.method != "POST"
            or principal.cancel_action != "interrupt"
            or not principal.path.startswith(
                f"/threads/{self.resolve(principal.binding_ref, principal.scope).thread_id}/runs/"
            )
            or not principal.path.endswith("/cancel")
        ):
            raise PermissionDenied("cancel ticket cannot update checkpoint state")
        # Native helper maps registered graph names to native assistant UUIDs.
        if event == "run":
            from langgraph_api.graph import get_assistant_id

            if str(value.get("assistant_id")) != get_assistant_id(source["graph"]):
                raise PermissionDenied("execution targets another graph")
        action = {"thread": "thread", "run": "run", "update": "cancel"}.get(event, "denied")
        body = {
            "mode": "consume",
            "run_id": principal.binding_ref,
            "tenant_id": principal.scope.tenant_id,
            "actor_id": principal.scope.actor_id,
            "operation_ref": ref,
            "action": action,
            "payload": value.get("payload") if event == "run" else None,
            "native_run_id": str(value["run_id"]) if value.get("run_id") else None,
        }
        self._request(body)

    def services(self, **options: Any) -> StorageServices:
        return StorageServices(
            authenticate=self.authenticate,
            resolve=self.resolve,
            authorize=self.authorize,
            check=self.check,
            **options,
        )
