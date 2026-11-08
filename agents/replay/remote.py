"""기존 읽기 전용 builder에 서울 ReplayAuthorizer 결과를 주입합니다."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied
from src.infrastructure.evaluation.replay_auth import ReplayAuthority

from agents.shared.storage import principal_for_user


class HttpReplayProvider:
    def __init__(self, authority: Any, graph_provider: Any):
        self.authority, self.graph_provider = authority, graph_provider

    def __call__(self, config: Any) -> Any:
        settings = config.get("configurable", {})
        principal = principal_for_user(settings.get("langgraph_auth_user"))
        if not principal.replay_grant:
            raise PermissionDenied("replay requires its canonical original grant")

        def checked(*, consume: bool = False) -> ReplayAuthority:
            self.authority.check(principal)
            value = self.authority._request(
                {
                    "mode": "replay",
                    "run_id": principal.binding_ref,
                    "tenant_id": principal.scope.tenant_id,
                    "actor_id": principal.scope.actor_id,
                    "ticket": principal.replay_grant,
                    "action": "consume" if consume else "check",
                }
            )
            access = value["access"]
            return ReplayAuthority(
                **{
                    **value,
                    "expires_at": datetime.fromisoformat(value["expires_at"]),
                    "access": ConversationAccess(
                        **{
                            **access,
                            "authorized_store_ids": frozenset(access["authorized_store_ids"]),
                        }
                    ),
                }
            )

        current = checked(consume=settings.get("__is_for_execution__") is True)
        return self.graph_provider(config, current, lambda: checked())
